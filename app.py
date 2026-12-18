import os,random,io,re,base64,uuid,threading,sys,hashlib,tempfile,logging
from collections import defaultdict
from contextlib import ExitStack
from urllib.parse import urlparse
from PIL import Image,ImageOps
from flask import Flask,request,send_file,abort,render_template_string
from werkzeug.exceptions import HTTPException
from storage import *
import engine,grade

app=Flask(__name__)
app.json.ensure_ascii=False
app.config.update(MAX_CONTENT_LENGTH=512*1024**2)
init()
locks=defaultdict(threading.RLock)
def check(ok,msg='请求无效'):
    if not ok:raise ValueError(msg)

@app.before_request
def local():
    if request.host.split(':')[0] not in ('127.0.0.1','localhost'):abort(403)
    if request.headers.get('Sec-Fetch-Site')=='cross-site' or (request.origin and urlparse(request.origin).netloc!=request.host):abort(403)
    if request.method=='POST' and request.headers.get('X-Study')!='1':abort(403)

@app.errorhandler(ValueError)
def invalid(e):
    diagnostics.record(logging.WARNING, f'request rejected endpoint={request.endpoint}',e)
    return dict(error=str(e)),400

# Credentials, arbitrary request bodies, and operations with no user input are not backed up.
RECOVERABLE={
    'session':('r','n','q','op','value'),
    'edit-answer':('id','stem','choices','type','answer','analysis','aimage','aimage_data','clear_crop','r','n'),
    'verify':('id','stem','choices','f','page','num','type','body','chapter','topic','af','ap','answer','analysis','custom','aimage','aimage_data','crop','acrop'),
    'bank':('act','b','name'), 'subject':('q','f','name'), 'appearance':('theme','nav'),
}

def recover_request():
    op=(request.view_args or {}).get('op')
    if op in RECOVERABLE and request.is_json:
        data=request.get_json(silent=True)
        if not isinstance(data,dict):return
        if op=='session' and not (d:=data.get('value')):return
        if op=='session' and isinstance(d,list) and not any(d):return
        if op=='bank' and data.get('act') not in ('new','rename'):return
        return diagnostics.emergency_save(op,{k:data[k] for k in RECOVERABLE[op] if k in data}) or False
    if request.endpoint=='upload' and request.form.get('cancel')!='1':
        # The original documents already exist outside the application.
        return diagnostics.emergency_save('upload',{k:request.form.getlist(k) for k in ('b','name','subjects')}) or False

@app.errorhandler(Exception)
def unexpected(e):
    if isinstance(e,HTTPException):return e
    diagnostics.record(logging.ERROR, f'request failed endpoint={request.endpoint}',e)
    denied=diagnostics.permission_error(e)
    message='数据访问权限不足。'+diagnostics.ADMIN if denied else '软件处理请求时发生错误。'
    payload=dict(error=message,code='permission-denied' if denied else 'internal-error',log_path=diagnostics.log_path())
    if denied:
        try:
            backup=recover_request()
        except (HTTPException,OSError,ValueError) as exc:
            diagnostics.record(logging.ERROR, 'could not read recovery input', exc)
            backup=False
        if backup is not None:payload['recovery_path']=backup
    if request.endpoint=='home':
        return render_template_string('<meta charset="utf-8"><h1>知序刷题</h1><p>{{ error }}</p><p>{% if log_path %}请将此 log 文件发送给开发者：{{ log_path }}{% else %}日志无法写入，请将报错截图发送给开发者。{% endif %}</p>',**payload),500
    return payload,500
@app.after_request
def protection(r):
    r.headers['X-Frame-Options']='DENY'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['Content-Security-Policy']="default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'"
    if not request.path.startswith('/static/'):r.headers['Cache-Control']='no-store'
    return r
@app.get('/instance')
def instance():
    return hashlib.sha256(str(Path(__file__).resolve().parent).lower().encode()).hexdigest()[:20]
@app.get('/')
def home():
    with db() as c:
        prefs=c.execute('select theme,nav from appearance where id=1').fetchone()
    theme,nav=prefs or ('light','side')
    html=(Path(app.static_folder)/'index.html').read_text('utf-8')
    return render_template_string(html,theme=theme,nav=nav)

upload_slots=threading.BoundedSemaphore(IMPORT_LIMIT)
upload_lock=threading.Lock()
uploads={}

@app.get('/templates/<fmt>')
def download_template(fmt):
    if fmt not in ('docx','xlsx','txt'):abort(404)
    return send_file(io.BytesIO(documents.template_file(fmt)),as_attachment=True,
                     download_name=documents.TEMPLATE_TITLE+'.'+fmt)

def stage_file(f,folder):
    name=Path(f.filename).name
    check(Path(name).suffix.lower()[1:] in documents.FORMATS,'不支持该文件格式')
    path=folder/(uuid.uuid4().hex+Path(name).suffix.lower())
    digest=hashlib.sha256()
    with path.open('xb') as out:
        while chunk:=f.read(1024*1024):
            digest.update(chunk)
            out.write(chunk)
    try:
        template=read_template(path,0)
        if request.form.get('template_only')=='1' and not template:
            raise documents.TemplateError('无法确认模板结构。请保留下载文件的标题、字段名和格式，或关闭「只按模板导入」。')
    except documents.TemplateError as exc:raise ValueError(name+' · '+str(exc)) from exc
    return name,path,digest.hexdigest()

@app.post('/upload/file')
def upload_file():
    # Keep uncommitted files outside the bank until the whole batch is ready.
    with upload_slots:
        f=request.files.get('files')
        check(f is not None,'请选择文件')
        tmp=tempfile.TemporaryDirectory(dir=ROOT)
        try:
            record=stage_file(f,Path(tmp.name))
            token=uuid.uuid4().hex
            with upload_lock:uploads[token]=(tmp,record,time.monotonic())
            return dict(token=token)
        except Exception:
            tmp.cleanup()
            raise

def expire_uploads():
    cutoff=time.monotonic()-3600
    with upload_lock:
        stale=[uploads.pop(k) for k in list(uploads) if uploads[k][2]<cutoff]
    for tmp,_,_ in stale:tmp.cleanup()

@app.post('/upload')
def upload():
    tokens=request.form.getlist('tokens')
    if tokens:
        with upload_lock:
            check(len(set(tokens))==len(tokens) and all(k in uploads for k in tokens),'上传已过期，请重新选择文件')
            staged=[uploads.pop(k) for k in tokens]
        try:
            if request.form.get('cancel')=='1':return {}
            return register_files([record for _,record,_ in staged])
        finally:
            for tmp,_,_ in staged:tmp.cleanup()
    # Existing clients can still send an entire multipart batch.
    with upload_slots,tempfile.TemporaryDirectory(dir=ROOT) as folder:
        files=request.files.getlist('files')
        check(files,'请选择文件')
        return register_files([stage_file(f,Path(folder)) for f in files])

def register_files(payloads):
    labels=request.form.getlist('subjects')
    check(not labels or len(labels)==len(payloads),'学科与文件数量不符，请重新选择')
    force=request.form.get('force')=='1'
    # Roll back moved files as well as database rows on a failed batch commit.
    with ExitStack() as rollback,db(True) as c:
        b=int(request.form.get("b") or 0)
        if b:get(c,'banks',b)
        existing=allrows(c,"select f.id,f.b,f.name,f.sha256,b.name as bank_name from files f join banks b on b.id=f.b where f.sha256!=''")
        by_hash={}
        for row in existing:
            by_hash.setdefault(row['sha256'],[]).append(row)
        fresh=[]
        dups=[]
        seen_batch=set()
        for n,(name,path,digest) in enumerate(payloads):
            if not force:
                hit=None
                if digest in seen_batch:
                    hit=dict(name=name,bank_name='本次上传列表',same_bank=True)
                elif digest in by_hash:
                    same=next((x for x in by_hash[digest] if b and x['b']==b),None)
                    ref=same or by_hash[digest][0]
                    hit=dict(name=name,existing_name=ref['name'],bank_name=ref['bank_name'],same_bank=bool(same))
                if hit:
                    dups.append(hit)
                    continue
            seen_batch.add(digest)
            fresh.append((name,path,digest,labels[n] if labels else ''))
        if not fresh and dups:
            parts=[f"「{d['name']}」（已存在于「{d['bank_name']}」）" for d in dups]
            return dict(duplicate=True,duplicates=dups,error='重复提交：'+'、'.join(parts)+'，无需重复导入'),409
        if not b:b=put(c,'banks',name=request.form.get('name','').strip() or Path(fresh[0][0]).stem,time=now())
        ids=[]
        known=subject_names(c,b)
        for name,staged,digest,custom_label in fresh:
            custom=subjects.clean(custom_label) if custom_label else ''
            label,reason=(custom,'手动指定') if custom else subjects.infer(name,known=known)
            path=staged.name
            staged.rename(ROOT/path)
            rollback.callback((ROOT/path).unlink,missing_ok=True)
            ids.append(put(c,'files',b=b,name=name,path=path,state='排队中',subject=label,subject_reason=reason,sha256=digest))
        c.commit()
        rollback.pop_all()
    for i in ids:pool.submit(import_file,i)
    return dict(b=b,ids=ids,skipped=dups)
@app.get('/source/<int:f>')
def source(f):
    with db() as c:r=get(c,'files',f)
    path=ROOT/r['path']
    if 'p' not in request.args:return send_file(path,as_attachment=True,download_name=r['name'])
    im=documents.preview(path,int(request.args['p']))
    return send_file(to_png(im),mimetype='image/png')
def to_png(im):
    out=io.BytesIO()
    im.save(out,'PNG')
    out.seek(0)
    return out
IMG_NAME=re.compile(r'^[a-f0-9]{32}\.png$')
def save_answer_image(data_url):
    check(isinstance(data_url,str) and data_url.startswith('data:image/') and ';base64,' in data_url,'请上传有效的图片文件')
    raw=base64.b64decode(data_url.split(';base64,',1)[1])
    check(len(raw)<=20*1024*1024,'图片不能超过 20 MB')
    try:
        im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
        im=im.convert('RGBA' if 'A' in im.getbands() else 'RGB')
    except Exception:
        raise ValueError('无法读取图片，请使用 PNG、JPG 或 WEBP 格式') from None
    im.thumbnail((2400,2400))
    folder=ROOT/'answer_images'
    folder.mkdir(exist_ok=True)
    name=uuid.uuid4().hex+'.png'
    im.save(folder/name,'PNG')
    return name
def remove_answer_image(name):
    if name and IMG_NAME.fullmatch(str(name)):
        (ROOT/'answer_images'/name).unlink(missing_ok=True)
def answer_image_data_uri(name):
    if not name or not IMG_NAME.fullmatch(str(name)):return ''
    p=ROOT/'answer_images'/name
    if not p.is_file():return ''
    return 'data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()
@app.get('/answer-image/<name>')
def answer_image(name):
    if not IMG_NAME.fullmatch(name):abort(404)
    p=ROOT/'answer_images'/name
    if not p.is_file():abort(404)
    return send_file(p,mimetype='image/png')
def crop_image(c,f,p,rect):
    check(isinstance(rect,list) and len(rect)==4 and all(0<=x<=1 for x in rect) and rect[0]<rect[2] and rect[1]<rect[3])
    im=documents.preview(ROOT/get(c,'files',f)['path'],p)
    im=im.crop(tuple(round(v*(im.width if i%2==0 else im.height)) for i,v in enumerate(rect)))
    im.thumbnail((1500,1500))
    return 'data:image/png;base64,'+base64.b64encode(to_png(im).read()).decode()
def page(c,f,p):
    rows=allrows(c,'select * from pages where f=? and p=?',f,p)
    check(rows,'找不到这一页')
    return rows[0]
def disclosed(c,q):
    src=q.get('source')
    result=dict(answer=q['answer'],analysis=q['analysis'],source=src,status=q['status'],
                generated=bool(q.get('generated')),knowledge_source=q.get('knowledge_source',''),
                candidates_count=len(q.get('candidates') or []))
    if q['status']=='答案待确认':
        result['suggestions']=list(dict.fromkeys(a['answer'] for a in q.get('candidates',[]) if a.get('answer')))[:8]
    if src and src.get('image') and IMG_NAME.fullmatch(str(src['image'])):
        result['image']='/answer-image/'+src['image']
    elif src and src.get('crop'):result['image']=crop_image(c,src['file'],src['page'],src['crop'])
    return result

def remember_edit(c,row):
    data=load(row['data'])
    image=(data.get('source') or {}).get('image')
    if image:data['_undo_image']=answer_image_data_uri(image)
    c.execute('insert or replace into last_edit values(?,?)',(row['id'],dump(data)))

def update_options(q,d):
    if q.get('type') not in TYPES[:2]:
        q.pop('edited_options',None)
        q.pop('edited_stem',None)
        return
    if 'choices' in d:
        values=d['choices']
        check(isinstance(values,list) and 2<=len(values)<=8 and all(isinstance(v,str) and 0<len(v.strip())<=10000 for v in values),'请填写 2 到 8 个非空选项')
        values=[v.strip() for v in values]
        check(len(set(values))==len(values),'选项重复，请核对')
        stem=d.get('stem')
        check(isinstance(stem,str) and (stem.strip() or q.get('crop')),'请填写题干')
        check(d.get('type') in TYPES[:2],'请选择单选或多选')
        q.update(edited_options=values,edited_stem=stem.strip(),type=d['type'])
    if d.get('answer','').strip() and ('choices' in d or 'edited_options' in q):
        opts=extract.question_options(q)
        key=grade.choice_key(d['answer'],opts)
        check(key and set(key)<={k for k,_ in opts},'标准答案须与当前选项对应，请核对答案字母')
        check((q['type']==TYPES[0])==(len(key)==1) or '不定项' in q['body'],'单选请填一个字母，多选请填多个字母')

def duplicate_groups(c,b,subject):
    groups=defaultdict(list)
    for r in allrows(c,"select q.*,coalesce(nullif(subject_override,''),f.subject) as subject from questions q join files f on f.id=q.f where q.b=? and q.id not in (select q from merged)",b):
        if subject and r['subject']!=subject:continue
        q=load(r['data'])
        body=extract.display_body(q)
        normalized=re.sub(r'\s+','',knowledge.strip_num(body))
        if not normalized or q.get('crop'):continue
        groups[(r['subject'],q['type'],normalized)].append(dict(id=r['id'],f=r['f'],page=q['page'],answer=q.get('answer') or q.get('status'),body=body))
    return [g for g in groups.values() if len(g)>1]

@app.get('/export/<int:b>')
def export_questions(b):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    out=io.BytesIO()
    book=Workbook(write_only=True)
    sheet=book.create_sheet('纠错题库')
    sheet.append(['题号','题型','题干',*'ABCDEFGH','答案','解析','学科','章节','知识点','状态'])
    with db() as c:
        items=listing(c,b)
        for item in items:
            if request.args.get('subject') and item['subject']!=request.args['subject']:continue
            q=load(get(c,'questions',item['id'])['data'])
            stem,opts=extract.option_fields(q) if q['type'] in TYPES[:2] else (q['body'],[])
            values=[str(item['id']),q['type'],knowledge.strip_num(stem),*(opts+['']*8)[:8],q.get('answer'),q.get('analysis'),item['subject'],q.get('chapter'),q.get('topic'),q.get('status')]
            row=[]
            for value in values:
                cell=WriteOnlyCell(sheet,value=str(value or ''))
                cell.data_type='s'
                row.append(cell)
            sheet.append(row)
    book.save(out)
    out.seek(0)
    return send_file(out,as_attachment=True,download_name='纠错题库.xlsx')

def verify(c,d):
    f=get(c,'files',d['f'])
    b=f['b']
    i=d.get('id')
    if i:
        row=get(c,'questions',i)
        check(row['f']==f['id'])
        q=load(row['data'])
    else:q=dict(file=f['id'],candidates=[])
    subject=(row['subject_override'] if i else '') or f['subject']
    if d['af']!=d['f'] and (d.get('answer') or d.get('acrop') or d.get('analysis')):
        check(get(c,'files',d['af'])['subject']==subject,'不能跨学科选取答案，请先核对文件的学科')
    check(d['type'] in TYPES)
    for key in ['body','answer','analysis']:
        txt=d.get(key,'')
        file=d['f'] if key=='body' else d['af']
        p=d['page'] if key=='body' else d['ap']
        check(get(c,'files',file)['b']==b)
        # DOCX runs can span print lines. An exact saved source candidate is
        # authoritative even when the PDF preview inserted spaces or wraps.
        if i and key!='body' and any((a['file'],a['page'],a.get(key))==(file,p,txt) for a in q['candidates']):
            continue
        if q.get('generated') or (d.get('custom') and key in ('answer','analysis')):
            continue
        if txt and (not i or txt!=q.get(key) or (key!='body' and (file,p)!=((q.get('source') or {}).get('file'),(q.get('source') or {}).get('page'))) or (key=='body' and q.get('page')!=p)):
            pages=allrows(c,'select txt from pages where f=? and p>=? order by p',file,p)
            raw='\n'.join(r['txt'] for r in pages)
            check(pages and 0<=raw.find(txt)<len(pages[0]['txt']),'文字必须逐字取自所选原文页，请在原文中选取')
    if i:remember_edit(c,row)
    if q.get('body')!=d.get('body'):
        q.pop('edited_options',None)
        q.pop('edited_stem',None)
    for k in ['page','num','body','type','chapter','topic','crop']:q[k]=d.get(k)
    update_options(q,d)
    check(q['body'].strip() or q['crop'],'请选取原题')
    if q['crop']:crop_image(c,f['id'],q['page'],q['crop'])
    if d.get('acrop'):crop_image(c,d['af'],d['ap'],d['acrop'])
    old_img=(q.get('source') or {}).get('image')
    img_name=save_answer_image(d['aimage_data']) if d.get('aimage_data') else (d.get('aimage') if d.get('aimage') and IMG_NAME.fullmatch(str(d.get('aimage'))) else None)
    if old_img and old_img!=img_name:remove_answer_image(old_img)
    method='自定义修改' if (d.get('custom') or d.get('aimage_data')) else '人工核对原文'
    a=dict(file=d['af'],page=d['ap'],answer=d['answer'],analysis=d['analysis'],crop=d.get('acrop'),image=img_name,method=method,uncertain=False)
    has=bool(a['answer'].strip() or a['crop'] or a['image'])
    q.update(source=a if has else None,answer=a['answer'],analysis=a['analysis'],manual=True,
        audited=[x['id'] for x in allrows(c,'select id from files where b=?',b)],review=False,status='已确认' if has else '暂无标准答案')
    if i:setq(c,i,q)
    else:put(c,'questions',b=b,f=f['id'],data=dump(q))
    c.execute("update files set state='待核对',checked=0 where id=?",(f['id'],))
    match(c,b)
    return {}

def edit_answer(c,d):
    row=get(c,'questions',d['id'])
    q=load(row['data'])
    remember_edit(c,row)
    update_options(q,d)
    old_src=q.get('source') or {}
    old_img=old_src.get('image')
    img_name=save_answer_image(d['aimage_data']) if d.get('aimage_data') else (d.get('aimage') if d.get('aimage') and IMG_NAME.fullmatch(str(d.get('aimage'))) else None)
    crop=None if (d.get('clear_crop') or img_name) else old_src.get('crop')
    ans=str(d.get('answer',''))
    analysis=str(d.get('analysis',''))
    a=dict(file=old_src.get('file',q['file']),page=old_src.get('page',q['page']),
           answer=ans,analysis=analysis,crop=crop,image=img_name,method='自定义修改',uncertain=False)
    has=bool(ans.strip() or crop or img_name)
    if d.get('r') is not None and get(c,'runs',d['r'])['mode']==MEMORY_MODE:
        check(has,'请填写标准答案或添加答案图片')
    if old_img and old_img!=img_name:remove_answer_image(old_img)
    q.update(source=a if has else None,answer=ans,analysis=analysis,manual=True,
             audited=[x['id'] for x in allrows(c,'select id from files where b=?',row['b'])],
             review=False,status='已确认' if has else '暂无标准答案')
    setq(c,row['id'],q)
    if d.get('r') is not None and d.get('n') is not None:
        entry=c.execute('select result from items where r=? and n=? and q=?',(d['r'],d['n'],row['id'])).fetchone()
        if entry and entry[0]:
            result=load(entry[0])
            result.pop('image',None)
            result.pop('suggestions',None)
            if img_name or crop:
                result.update(score=None,note='请对照答案图片自评')
            result.update(disclosed(c,q))
            c.execute('update items set result=? where r=? and n=?',(dump(result),d['r'],d['n']))
            if img_name or crop:recompute_question_stats(c,row['id'])
    return disclosed(c,q)

MEMORY_MODE='背题模式'

def practice_scope(c,d):
    b=d['b']
    mode=d['mode']
    mark={'收藏题目':'fav','不会的题':'focus','已掌握':'master','易错题':'frequent'}.get(mode)
    if mark and not b:
        b=None
    else:
        get(c,'banks',b)
    qs=listing(c,b)
    if mark:
        if 'previous' in d:
            previous=get(c,'runs',d['previous'])
            check(previous['mode']==mode,'请选择相同类型的练习')
            ids={row[0] for row in c.execute('select q from items where r=?',(previous['id'],))}
            qs=[q for q in qs if q['id'] in ids]
        elif 'ids' in d:
            check(isinstance(d['ids'],list) and all(type(i)==int for i in d['ids']))
            ids=set(d['ids'])
            qs=[q for q in qs if q['id'] in ids]
    subject=d.get('subject') or ''
    if mode=='单题练习' and d.get('id'):
        subject=next((q['subject'] for q in qs if q['id']==d['id']),'')
    if not subject:
        labels={q['subject'] for q in qs}
        check(len(labels)<=1,'当前题库包含多门学科，请先选择学科')
        subject=next(iter(labels),'')
    if subject!='*':qs=[q for q in qs if q['subject']==subject]
    filters={MEMORY_MODE:lambda q:q['has_original'],
        '未做题目':lambda q:not q['attempts'],'错题重做':lambda q:q['wrong'],'历史错题':lambda q:q['errors'],
        '不熟悉':lambda q:q['level']=='不熟悉','重点复习':lambda q:q['focus'] or q['frequent'],
        '智能复习':lambda q:q['focus'] or q['frequent'] or (q['attempts'] and q['due']<=now())}
    if mode not in ('顺序全量','随机全量','错题优先全量'):
        for key in ('type','chapter','topic','id'):
            if d.get(key):qs=[q for q in qs if q[key]==d[key]]
    scope=qs
    if mark:qs=[q for q in scope if q[mark]]
    elif mode in filters:qs=list(filter(filters[mode],scope))
    return b,subject,scope,qs

def newrun(c,d):
    mode=d['mode']
    b,subject,scope,qs=practice_scope(c,d)
    if mode==MEMORY_MODE:
        check(qs,'当前范围没有已确认的原文答案，请调整筛选或核对导入报告。')
    if mode=='智能复习' and scope and not qs:
        raise ValueError(f'当前范围共 {len(scope)} 题，没有到期或标记不会的题。可切换到「按条件练习」。')
    if mode in ('收藏题目','不会的题','已掌握','易错题'):
        check(qs,f'当前范围没有{mode}，请调整筛选条件')
    check(qs,'没有符合条件的题目')
    deadline=0
    if mode=='随机全量' or (d.get('random') and '全量' not in mode):random.shuffle(qs)
    if mode=='错题优先全量':qs.sort(key=lambda q:(-q['frequent'],-q['wrong'],-q['mistakes']))
    if mode in ('易错题','重点复习','错题重做') and not d.get('random'):
        qs.sort(key=lambda q:(-q['frequent'],-q['mistakes']))
    if mode=='智能复习':
        qs.sort(key=lambda q:(-q['frequent'],-q['mistakes'],-q['focus'],-q['wrong'],q['due']))
    if mode=='模拟考试':
        count=int(d['count'] or len(qs))
        minutes=int(d['minutes'])
        check(0<count<=len(qs) and 0<minutes<=1440,f'范围内共 {len(qs)} 题，请核对题量和时长')
        qs=qs[:count]
        deadline=now()+minutes*60
    r=put(c,'runs',b=b,mode=mode,started=now(),deadline=deadline,subject=subject,
          shuffle_options=int(d.get('shuffle_options') is True))
    c.executemany('insert into items(r,n,q) values (?,?,?)',((r,n,q['id']) for n,q in enumerate(qs)))
    return dict(r=r)
def save_result(c,r,n,qid,res):
    if not c.execute('update items set result=?,at=? where r=? and n=? and result is null',(dump(res),now(),r,n)).rowcount:return
    score=res['score']
    if score is None:return
    if score<100:
        c.execute('update questions set wrong=1,streak=0,master=0,due=? where id=?',(now(),qid))
    else:
        s=get(c,'questions',qid)['streak']+1
        c.execute('update questions set streak=?,master=max(master,?),due=? where id=?',(s,int(s>=3),now()+86400*min(60,2**min(s-1,6)),qid))

def assess(c,i,q,exam):
    user=load(i['draft'])
    missing=not user or isinstance(user,list) and not any(user)
    if missing and not exam:raise ValueError('请先作答')
    ref=disclosed(c,q)
    ref_pic=answer_image_data_uri((q.get('source') or {}).get('image')) or ref.get('image')
    pics=[ref_pic,user] if ref_pic and str(user).startswith('data:image/png') else []
    if missing:res=dict(score=0 if q['status']=='已确认' and q['type'] in TYPES[:4] and not pics and not ref.get('image') else None,note='未作答')
    else:res=grade.grade(q,user,pics)
    return {**res,**ref}

def shuffled_choices(run,q,data):
    # Each row keeps its original key for drafts and grading. Only the visible
    # label changes. Question IDs survive navigation and reordering the run.
    opts=data['options']
    if not run['shuffle_options'] or q['type'] not in TYPES[:2] or len(opts)<2:return
    stem,texts=extract.option_fields(q)
    if len(texts)!=len(opts) or not all(texts):return
    content='\n'.join([stem,*texts])
    if re.search(r'(?:选项|选择|答案为)\s*[A-HＡ-Ｈ]|[A-HＡ-Ｈ]\s*(?:项|选项|[和与或、,，及]\s*[A-HＡ-Ｈ]|均对|均错)|(?:前|后)[两二三四]项|\b[A-H]\s+(?:and|or)\s+[A-H]\b',content):
        return
    movable=[i for i,t in enumerate(texts) if not re.search(r'以上|上述|前述|上列|下列各项|\b(?:above|below)\b',t,re.I)]
    if len(movable)<2:return
    order=movable.copy()
    rng=random.Random(f"{run['id']}:{run['started']}:{data['id']}")
    rng.shuffle(order)
    if order==movable:
        i,j=rng.sample(range(len(order)),2)
        order[i],order[j]=order[j],order[i]
    positions=list(range(len(opts)))
    for dest,src in zip(movable,order):positions[dest]=src
    data['display_options']=[[opts[src][0],opts[dest][0]+'. '+texts[src]] for dest,src in enumerate(positions)]

def session(d):
    r=int(d['r'])
    with locks[r],db() as c:
        run=get(c,'runs',r)
        exam=bool(run['deadline'])
        memory=run['mode']==MEMORY_MODE
        op=d.get('op','read')
        if memory:check(op in ('read','end-practice','shuffle-options'),'背题模式仅记录浏览进度')
        n=int(d.get('n',run['pos']))
        def item():return allrows(c,'select * from items where r=? and n=?',r,n)[0]
        count=c.execute('select count(*) from items where r=?',(r,)).fetchone()[0]
        check(0<=n<count)
        i=item()
        rec=get(c,'questions',i['q'])
        q=load(rec['data'])
        expired=exam and now()>=run['deadline']
        if not exam and op=='reset-item':
            if i['result'] and i['at'] is not None:
                put(c,'prior_attempts',r=r,q=i['q'],draft=i['draft'],result=i['result'],at=i['at'])
            c.execute("update items set draft='null',shown=0,result=null,at=null where r=? and n=?",(r,n))
            c.execute("update runs set done=0 where id=?",(r,))
            c.commit()
            i=item()
            run=get(c,'runs',r)
        if not exam and op=='reset-run':
            qids=[x[0] for x in c.execute('select distinct q from attempt_history where r=?',(r,))]
            c.execute('delete from prior_attempts where r=?',(r,))
            c.execute("update items set seen=0,marked=0,draft='null',shown=0,result=null,at=null where r=?",(r,))
            c.execute("update runs set pos=0,done=0 where id=?",(r,))
            for qid in qids:recompute_question_stats(c,qid)
            n=0
            c.commit()
            i=item()
            rec=get(c,'questions',i['q'])
            q=load(rec['data'])
            run=get(c,'runs',r)
        if not exam and op=='resume-practice' and run['done']:
            check(c.execute('select 1 from items where r=? and result is null',(r,)).fetchone(),'本轮已全部答完')
            c.execute('update runs set done=0 where id=?',(r,))
            run=get(c,'runs',r)
        if not run['done'] and not expired:
            if op=='shuffle-options' and not exam:
                check(isinstance(d.get('enabled'),bool),'请选择是否打乱选项')
                c.execute('update runs set shuffle_options=? where id=?',(d['enabled'],r))
            if not exam and op=='end-practice':
                if not memory and not i['result'] and 'value' in d:
                    c.execute('update items set draft=? where r=? and n=?',(dump(d['value']),r,n))
                c.execute('update runs set done=? where id=?',(now(),r))
            if op in ('draft','submit') and not i['result']:
                c.execute('update items set draft=? where r=? and n=?',(dump(d['value']),r,n))
                c.commit()
                i=item()
            if op=='mark':c.execute('update items set marked=1-marked where r=? and n=?',(r,n))
            if op=='draft':return {}
            if op=='reorder' and not exam:
                order=d.get('order','shuffle')
                rows=allrows(c,"select i.q,i.n,i.result is not null as answered,q.wrong,q.focus from items i join questions q on q.id=i.q where i.r=? order by i.n",r)
                cur_qid=i['q']
                if order=='shuffle':
                    done_rows=[x for x in rows if x['answered']]
                    todo_rows=[x for x in rows if not x['answered']]
                    if len(todo_rows)>1:
                        before=[x['q'] for x in todo_rows]
                        for _ in range(4):
                            random.shuffle(todo_rows)
                            if [x['q'] for x in todo_rows]!=before:break
                        ordered=done_rows+todo_rows
                        n=len(done_rows)
                    else:
                        ordered=list(rows)
                        random.shuffle(ordered)
                        n=0
                elif order=='sequence':
                    ordered=sorted(rows,key=lambda x:x['q'])
                    n=next((idx for idx,x in enumerate(ordered) if x['q']==cur_qid),0)
                elif order=='wrong':
                    counts=dict(c.execute("""select h.q,count(*) from attempt_history h join items i
                        on i.q=h.q and i.r=? join questions q on q.id=h.q
                        where h.score<100 and not h.skipped and not q.master group by h.q""",(r,)))
                    ordered=sorted(rows,key=lambda x:(x['answered'],-counts.get(x['q'],0),-x['wrong'],-x['focus'],x['q']))
                    n=0
                elif order=='unanswered':
                    ordered=[x for x in rows if not x['answered']]+[x for x in rows if x['answered']]
                    n=0
                else:raise ValueError('未知排序方式')
                c.execute('update items set n=n+1000000 where r=?',(r,))
                for idx,row in enumerate(ordered):
                    c.execute('update items set n=? where r=? and q=?',(idx,r,row['q']))
                c.commit()
                i=item()
                rec=get(c,'questions',i['q'])
                q=load(rec['data'])
            if op=='reveal' and not exam:c.execute('update items set shown=1 where r=? and n=?',(r,n))
            if op=='hide' and not exam:c.execute('update items set shown=0 where r=? and n=?',(r,n))
            if op=='submit' and not exam and not i['result']:
                res=assess(c,i,q,False)
                save_result(c,r,n,i['q'],res)
                if not c.execute('select 1 from items where r=? and result is null',(r,)).fetchone():
                    c.execute('update runs set done=? where id=?',(now(),r))
        if exam and not run['done'] and (op=='finish' or expired):
            scores=[]
            for row in allrows(c,'select * from items where r=? order by n',r):
                data=load(get(c,'questions',row['q'])['data'])
                scores.append((row,assess(c,row,data,True)))
            for row,res in scores:save_result(c,r,row['n'],row['q'],res)
            c.execute('update runs set done=? where id=?',(now(),r))
        if not memory or not run['done']:
            c.execute("update items set seen=1 where r=? and n=?",(r,n))
        c.execute("update runs set pos=? where id=?",(n,r))
        run=get(c,'runs',r)
        i=item()
        result=load(i['result']) if i['result'] else None
        data=public(q)
        rec=get(c,'questions',i['q'])
        data['subject']=rec['subject_override'] or get(c,'files',rec['f'])['subject']
        mistakes=c.execute('select count(*) from attempt_history where q=? and score<100 and not skipped',(i['q'],)).fetchone()[0]
        data.update(wrong=rec['wrong'],mistakes=mistakes,frequent=is_frequent(mistakes,rec['master']))
        if q.get('crop'):data['image']=crop_image(c,q['file'],q['page'],q['crop'])
        data.update(id=i['q'],fav=rec['fav'],focus=rec['focus'],master=rec['master'],streak=rec['streak'],options=extract.question_options(q),stem=extract.option_fields(q)[0] if q['type'] in TYPES[:2] else q['body'],blanks=grade.blanks(q['body']))
        nav=allrows(c,"""select n,seen,marked,result is not null as answered,
          case when ? then json_extract(result,'$.score') end as score,
          exists(select 1 from json_each(draft) where value is not null and value!='') as filled
          from items where r=? order by n""",bool(run["done"] and not exam),r)
        if exam and run['done']:
            for row in allrows(c,'select n,data,result from items join questions on q=id where r=? order by n',r):
                qq=load(row['data'])
                nav[row['n']].update(score=load(row['result'])['score'],type=qq['type'],topic=qq['topic'] or qq['chapter'] or qq['type'])
        if memory:
            # An answer may have been edited or unconfirmed since this list was saved.
            ref=disclosed(c,q) if has_memory_answer(q) else None
        else:
            ref=result or (disclosed(c,q) if i['shown'] and not exam else None)
        shuffled_choices(run,q,data)
        if ref and q['type'] in TYPES[:2] and (memory or 'display_options' in data):
            ref['letters']=grade.choice_key(ref['answer'],data['options'])
        return dict(run=run,q=data,nav=nav,value=load(i['draft']),result=result,ref=ref,now=now())


def batch_review(c,ids):
    check(isinstance(ids,list) and ids and all(type(i)==int and i>0 for i in ids),'请选择待核对资料')
    result=dict(checked=0,confirmed=0,remaining=[],skipped=0)
    for fid in dict.fromkeys(ids):
        f=get(c,'files',fid)
        if f['state']!='待核对':
            result['skipped']+=1
            continue
        report=load(f['report'])
        rows=allrows(c,'select id,data from questions where f=? order by id',fid)
        before=len(result['remaining'])
        for row in rows:
            q=load(row['data'])
            pending=q.get('review') or q['status']!='已确认'
            if pending and not q.get('manual') and not q.get('generated') and q['type']!=TYPES[-1]:
                candidates=q.get('candidates',[])
                if len(candidates)==1 and not candidates[0].get('uncertain') and candidates[0].get('file')==fid and q['body'].strip():
                    q['review']=False
                    extract.resolve(q)
            reason=''
            if q.get('review') or q['status']!='已确认':
                reason='题目待确认' if q.get('review') else q['status']
            elif q['type'] in TYPES[:4] and not (q.get('source') or {}).get('image') and not (q.get('source') or {}).get('crop'):
                # Only validate the answer format locally. Never submit a practice attempt.
                probe=grade.grade(q,[''] if q['type']==TYPES[3] else '')
                if probe['score'] is None:reason=probe['note']
            if reason:
                result['remaining'].append(dict(id=row['id'],file=fid,reason=reason))
            elif pending:
                setq(c,row['id'],q)
                result['confirmed']+=1
        if not rows or report.get('detected',0)>len(rows)+len(report.get('excluded',[])) or report.get('failed'):
            result['remaining'].append(dict(file=fid,reason='请检查识别数量或解析提示'))
        if len(result['remaining'])==before:
            report['batch_checked']=True
            c.execute("update files set checked=1,state='已核对',report=? where id=?",(dump(report),fid))
            result['checked']+=1
    return result

@app.post('/api/<op>')
def api(op):
    d=request.get_json()
    if op=='support-event':
        kind=d.get('kind')
        check(kind in ('script-error','request-failed'))
        diagnostics.record(logging.ERROR, 'frontend '+kind)
        return dict(log_path=diagnostics.log_path())
    if op=='emergency-draft':
        check(type(d.get('r')) is int and type(d.get('n')) is int and 'value' in d)
        return dict(recovery_path=diagnostics.emergency_save('session',{**{k:d[k] for k in ('r','n','q','value') if k in d},'op':'draft'}) or False)
    if op=='range-preview':
        with db() as c:
            _,_,scope,qs=practice_scope(c,d)
        return dict(total=len(scope),available=len(qs),attempted=sum(bool(q['attempts']) for q in scope))
    if op=='appearance':
        theme,nav=d.get('theme'),d.get('nav')
        check(theme in ('light','dark') and nav in ('side','top'),'无效的外观设置')
        with db(True) as c:
            c.execute('insert or replace into appearance(id,theme,nav) values(1,?,?)',(theme,nav))
        return dict(theme=theme,nav=nav)
    if op=='update':
        import updates
        if d.get('action')=='restart':
            with db() as c:
                check(not c.execute("select 1 from files where state not in ('待核对','已核对','解析失败') limit 1").fetchone(),'正在导入资料，请完成后再重启。')
                check(not c.execute('select 1 from runs where done=0 and deadline>0 limit 1').fetchone(),'模拟考试还在进行，请交卷后再重启。')
        return updates.request_update(d)
    if op=='subject-preview':
        with db() as c:known=subject_names(c,d.get('b'))
        return dict(labels=[subjects.infer(name,known=known)[0] for name in d['names']])
    if op=='connection':return engine.configure(d)
    if op=='suggest':
        with db() as c:
            q=load(get(c,'questions',d['id'])['data'])
        return engine.suggest(q)
    if op=='session':return session(d)
    if op=='repair':
        with locks[('repair',d['f'])]:
            return repair_questions(d['f'])
    with db(op not in ['state','page','report','history','detail']) as c:
        if op=='state':
            return dict(banks=allrows(c,'select * from banks order by id desc'),
                files=allrows(c,'select id,name,b,state,checked,subject,subject_reason,(select count(*) from pages where f=files.id) as total from files order by id desc'),
                questions=listing(c),types=TYPES,
                runs=allrows(c,"""select runs.*,count(n) total,case when mode=? then sum(seen) else count(at) end completed
                    from runs join items on r=id group by id order by id desc""",MEMORY_MODE),
                history=allrows(c,"select r,n,q,at,score,prior from attempt_history order by at desc,r desc,n,prior=0 desc,prior desc"),
                connection=engine.public(),remote=bool(engine.current),vision=bool(engine.current.get('vision')),
                log_path=diagnostics.log_path(),support=diagnostics.background_issue())
        if op=='delete-runs':
            ids=d.get('ids')
            check(isinstance(ids,list) and ids and all(type(i)==int and i>0 for i in ids),'请选择学习记录')
            selected=dump(sorted(set(ids)))
            where=' in (select value from json_each(?))'
            affected=[r[0] for r in c.execute('select distinct q from attempt_history where r'+where,(selected,))]
            count=c.execute('delete from runs where id'+where,(selected,)).rowcount
            for qid in affected:recompute_question_stats(c,qid)
            return dict(deleted=count)
        if op=='subject':
            name=subjects.clean(d['name'])
            if d.get('q'):
                q=get(c,'questions',d['q'])
                f=get(c,'files',q['f'])
                c.execute("update questions set subject_override=? where id=?",('' if name==f['subject'] else name,q['id']))
            else:
                f=get(c,'files',d['f'])
                if name:reason='手动指定'
                else:
                    text='\n'.join(row[0] for row in c.execute('select txt from pages where f=? order by p',(f['id'],)))
                    name,reason=subjects.infer(f['name'],text)
                c.execute("update files set subject=?,subject_reason=? where id=?",(name,reason,f['id']))
            match(c,f['b'])
            return dict(subject=name or f['subject'])
        if op=='bank':
            b=d.get('b')
            act=d['act']
            if act in ('new','rename'):
                name=d['name'].strip()
                check(name,'请输入题库名称')
                if act=='new':b=put(c,'banks',name=name,time=now())
                else:c.execute('update banks set name=? where id=?',(name,b))
            if act=='merge':
                dest=d['dest']
                check(dest!=b)
                get(c,'banks',dest)
                for table in ['files','questions','runs']:c.execute('update '+table+' set b=? where b=?',(dest,b))
                c.execute('delete from banks where id=?',(b,))
                match(c,dest)
                b=dest
            if act=='delete':
                affected=mixed_runs(c,b)
                paths=[ROOT/f['path'] for f in allrows(c,'select path from files where b=?',b)]
                imgs=[(load(r['data']).get('source') or {}).get('image') for r in allrows(c,'select data from questions where b=?',b)]
                c.execute('delete from banks where id=?',(b,))
                compact_runs(c,affected)
                c.commit()
                for file in paths:
                    file.unlink(missing_ok=True)
                    file.with_suffix('.pdf').unlink(missing_ok=True)
                for name in imgs:remove_answer_image(name)
            return dict(b=b)
        if op=='page':
            pg=page(c,d['f'],d['p'])
            pg['visual']=(ROOT/get(c,'files',d['f'])['path']).suffix in ['.jpg','.png','.jpeg'] or (ROOT/get(c,'files',d['f'])['path']).with_suffix('.pdf').exists()
            return pg
        if op=='report':
            f=get(c,'files',d['f'])
            report=load(f['report'])
            if f['state'] in ('待核对','已核对'):report['health']=inspect_questions(c,f)[0]
            return report
        if op=='detail':
            q=load(get(c,'questions',d['id'])['data'])
            q['canUndo']=bool(c.execute('select 1 from last_edit where q=?',(d['id'],)).fetchone())
            if q['type'] in TYPES[:2]:q['stem'],q['choices']=extract.option_fields(q)
            return q
        if op=='undo-edit':
            i=d['id']
            row=c.execute('select data from last_edit where q=?',(i,)).fetchone()
            check(row,'没有可撤销的修改')
            q=load(row[0])
            src=q.get('source') or {}
            if src:check(c.execute('select 1 from files where id=?',(src['file'],)).fetchone(),'原答案文件已移除')
            image=q.pop('_undo_image',None)
            if image and not answer_image_data_uri(src['image']):src['image']=save_answer_image(image)
            setq(c,i,q)
            refresh_results(c,i,q,corrected=True)
            c.execute('delete from last_edit where q=?',(i,))
            c.execute("update files set state='待核对',checked=0 where id=?",(q['file'],))
            return {}
        if op=='duplicates':
            return dict(groups=duplicate_groups(c,d['b'],d.get('subject')),merged=allrows(c,'select q,kept from merged join questions on q=id where b=?',d['b']))
        if op=='merge':
            keep=d['keep']
            group=next((g for g in duplicate_groups(c,d['b'],None) if any(x['id']==keep for x in g)),[])
            check(group and sorted(x['id'] for x in group)==sorted(d['ids']),'题目已变化，请重新检查')
            for x in group:
                if x['id']==keep:continue
                c.execute('update merged set kept=? where kept=?',(keep,x['id']))
                c.execute('insert into merged values(?,?)',(x['id'],keep))
            return {}
        if op=='unmerge':
            c.execute('delete from merged where q=?',(d['id'],))
            return {}
        if op=='cause':
            r,n,cause=d['r'],d['n'],d['cause']
            check(cause in ('自己做错','识别有误','标准答案有误'))
            row=c.execute('select q,result from items where r=? and n=?',(r,n)).fetchone()
            check(row and row[1])
            result=load(row[1])
            score=result.get('original_score',result.get('score'))
            check(score is not None and score<100)
            result.update(cause=cause,original_score=score,score=score if cause=='自己做错' else None)
            c.execute('update items set result=? where r=? and n=?',(dump(result),r,n))
            recompute_question_stats(c,row[0])
            return {}
        if op=='verify':return verify(c,d)
        if op=='edit-answer':return edit_answer(c,d)
        if op=='dismiss':
            i=d['id']
            row=get(c,'questions',i)
            check(not c.execute('select 1 from items where q=?',(i,)).fetchone(),'本题已加入练习，不能移除')
            f=get(c,'files',row['f'])
            report=load(f['report'])
            report.setdefault('excluded',[]).append(load(row['data']))
            c.execute('delete from questions where id=?',(i,))
            c.execute("update files set checked=0,state='待核对',report=? where id=?",(dump(report),row['f']))
            match(c,row['b'])
            return {}
        if op=='batch-review':return batch_review(c,d.get('ids'))
        if op=='check':
            f=get(c,'files',d['f'])
            check(f['state']=='待核对')
            rows=[load(q['data']) for q in allrows(c,'select data from questions where f=?',f['id'])]
            check(not any(q['review'] or q['status']=='答案待确认' for q in rows),'请先处理所有待确认题目')
            check(len(rows)==int(d['count']),f"已提取 {len(rows)} 题，差额 {int(d['count'])-len(rows)} 题，请从原文补录或排除非题目")
            c.execute("update files set checked=1,state='已核对',report=json_remove(report,'$.batch_checked') where id=?",(f['id'],))
            return {}
        if op=='flag':
            k=d['k']
            check(k in ('fav','wrong','master','focus'))
            if k=='master':
                c.execute('update questions set streak=case when master=1 then 0 else streak end, master=1-master where id=?',(d['id'],))
            else:
                c.execute('update questions set '+k+'=1-'+k+' where id=?',(d['id'],))
            row=get(c,'questions',d['id'])
            saved={k:row[k],'streak':row['streak']}
            if k=='master':
                mistakes=c.execute('select count(*) from attempt_history where q=? and score<100 and not skipped',(row['id'],)).fetchone()[0]
                saved['frequent']=is_frequent(mistakes,row['master'])
            return saved
        if op=='new':return newrun(c,d)
        if op=='retry':
            check(get(c,'files',d['f'])['state']=='解析失败')
            c.execute("update files set state='排队中' where id=?",(d['f'],))
            pool.submit(import_file,d['f'])
            return {}
        if op=='reparse':
            f=get(c,'files',d['f'])
            check(f['state'] in ('待核对','已核对','解析失败'))
            c.execute("update files set state='排队中' where id=?",(d['f'],))
            pool.submit(reparse_file,d['f'])
            return {}
        if op=='reset-bank':
            b=int(d['b'])
            get(c,'banks',b)
            subj=d.get('subject') or ''
            if not subj or subj=='*':
                affected=mixed_runs(c,b)
                c.execute('delete from runs where b=?',(b,))
                c.execute('delete from items where q in (select id from questions where b=?)',(b,))
                compact_runs(c,affected)
                c.execute('update questions set wrong=0,master=0,streak=0,due=0,focus=0 where b=?',(b,))
            else:
                qids=[r[0] for r in c.execute("select q.id from questions q join files f on f.id=q.f where q.b=? and coalesce(nullif(q.subject_override,''),f.subject)=?",(b,subj))]
                if qids:
                    marks=','.join('?' for _ in qids)
                    affected=[r[0] for r in c.execute(f'select distinct r from items where q in ({marks})',qids)]
                    c.execute(f'delete from items where q in ({marks})',qids)
                    compact_runs(c,affected)
                    c.execute(f'update questions set wrong=0,master=0,streak=0,due=0,focus=0 where id in ({marks})',qids)
            return dict(b=b)
        if op=='delete-file':
            f=get(c,'files',d['f'])
            check(f['state'] in ('待核对','已核对','解析失败'),'文件正在解析中，请稍后再删除')
            path=ROOT/f['path']
            imgs=[(load(r['data']).get('source') or {}).get('image') for r in allrows(c,'select data from questions where f=?',f['id'])]
            affected=[r[0] for r in c.execute('select distinct i.r from items i join questions q on q.id=i.q where q.f=?',(f['id'],))]
            c.execute('delete from files where id=?',(f['id'],))
            compact_runs(c,affected)
            match(c,f['b'])
            c.commit()
            path.unlink(missing_ok=True)
            path.with_suffix('.pdf').unlink(missing_ok=True)
            for name in imgs:remove_answer_image(name)
            return dict(b=f['b'])
    abort(404)

def timer():
    while True:
        time.sleep(3)
        try:
            expire_uploads()
            with db() as c:ids=allrows(c,"select id from runs where done=0 and deadline>0 and deadline<=?",now())
        except (OSError,sqlite3.Error) as e:
            diagnostics.background_failure('timer storage check failed',e)
            continue
        for r in ids:
            try:session(dict(r=r['id']))
            except Exception as e:diagnostics.background_failure('timer could not close exam',e)

def open_server():
    import socket
    from waitress import create_server
    try:
        preferred=int(os.getenv('PORT','8765'))
    except ValueError:
        preferred=8765
    if not 0<=preferred<=65535:
        preferred=8765
    # Hand the bound socket to Waitress so no other process can claim it in between.
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:
            listener.bind(('127.0.0.1',preferred))
        except OSError:
            listener.bind(('127.0.0.1',0))
        http=create_server(app,sockets=[listener],threads=8,max_request_body_size=536870912)
    except Exception:
        listener.close()
        raise
    threading.Thread(target=timer,daemon=True).start()
    return http

def run_server(http):
    diagnostics.record(logging.INFO, 'local study service started')
    if os.getenv('STUDY_WINDOW')=='1':
        threading.Thread(target=http.run,daemon=True).start()
        sys.stdin.readline()
        http.task_dispatcher.shutdown(cancel_pending=False,timeout=15)
        http.close()
    else:http.run()

if __name__=='__main__':
    http=open_server()
    print(f'http://127.0.0.1:{http.effective_port}/',flush=True)
    run_server(http)

