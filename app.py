import zipfile,zlib
import os,random,io,re,base64,uuid,threading,sys,hashlib,tempfile,logging
from collections import Counter,defaultdict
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

def copy_upload(f,folder):
    name=Path(f.filename).name
    check(Path(name).suffix.lower()[1:] in documents.FORMATS,'不支持该文件格式')
    path=folder/(uuid.uuid4().hex+Path(name).suffix.lower())
    digest=hashlib.sha256()
    with path.open('xb') as out:
        while chunk:=f.read(1024*1024):
            digest.update(chunk)
            out.write(chunk)
    return name,path,digest.hexdigest()

def stage_file(f,folder):
    name,path,digest=copy_upload(f,folder)
    try:
        template=read_template(path,0)
        if request.form.get('template_only')=='1' and not template:
            raise documents.TemplateError('无法确认模板结构。请保留下载文件的标题、字段名和格式，或关闭「只按模板导入」。')
    except documents.TemplateError as exc:raise ValueError(name+' · '+str(exc)) from exc
    return name,path,digest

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
    destination=request.form.get('destination','bank')
    check(destination in ('bank','subjects'),'请选择导入方式')
    separate=destination=='subjects'
    force=request.form.get('force')=='1'
    # Roll back moved files as well as database rows on a failed batch commit.
    with ExitStack() as rollback,db(True) as c:
        b=int(request.form.get("b") or 0)
        if separate:
            check(not b and not request.form.get('name','').strip(),'按学科导入无需选择题库')
            b=subject_library(c)
        elif b:
            check(not get(c,'banks',b)['subject_library'],'请选择按学科导入')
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
        if separate and not b:b=put(c,'banks',name='我的学科',time=now(),subject_library=1)
        elif not b:b=put(c,'banks',name=request.form.get('name','').strip() or Path(fresh[0][0]).stem,time=now())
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
    return dict(b=b,ids=ids,skipped=dups,destination=destination)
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
def validate_rect(rect):
    check(isinstance(rect,list) and len(rect)==4 and all(type(x) in (int,float) and 0<=x<=1 for x in rect)
          and rect[0]<rect[2] and rect[1]<rect[3],'请在原图上重新框选文字')

def crop_image(c,f,p,rect):
    validate_rect(rect)
    im=documents.preview(ROOT/get(c,'files',f)['path'],p)
    im=im.crop(tuple(round(v*(im.width if i%2==0 else im.height)) for i,v in enumerate(rect)))
    check(im.width and im.height,'选区太小，请重新框选')
    im.thumbnail((1500,1500))
    return 'data:image/png;base64,'+base64.b64encode(to_png(im).read()).decode()

def extract_region(d):
    f,p,rect=d.get('f'),d.get('p'),d.get('rect')
    check(type(f) is int and type(p) is int and p>0)
    validate_rect(rect)
    cloud=d.get('cloud') is True
    with db() as c:
        page(c,f,p)
        path=ROOT/get(c,'files',f)['path']
        if cloud:pic=crop_image(c,f,p,rect)
    if cloud:
        text=engine.ask('仅逐字转录图中文字，保留换行、选项字母及符号，不解题或推测。无文字时返回空字符串。返回 {"text":"原文"}。',
                        '转录选区',[pic]).get('text')
        check(isinstance(text,str) and text.strip(),'未识别出文字，请重新框选或手动填写')
    else:
        text=documents.region_text(path,p,rect)
        if not text.strip() or '\ufffd' in text:return dict(needs_vision=True)
    value=re.sub(r'^\s*(?:【(?:标准|参考|正确)?答案】\s*[:：]?|(?:标准|参考|正确)?答案\s*[:：])\s*','',text).strip()
    check(value,'请框选答案内容，当前只选中了标题')
    if d.get('type') in TYPES[:2]:value=extract.selection_letters(value) or value
    return dict(text=value)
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

# Portable banks contain only current question content and referenced images.
# Never restore database IDs, paths, settings, attempts or arbitrary archive members.
PACK_LIMIT=400*1024**2
PACK_TEXT=32*1024**2
PACK_IMAGE=32*1024**2

def pack_picture(raw):
    try:
        with Image.open(io.BytesIO(raw),formats=['PNG']) as im:
            check(max(im.size)<=4096 and im.width*im.height<=8000000,'题库包中的图片尺寸过大')
            clean=im.convert('RGBA' if 'A' in im.getbands() else 'RGB')
            clean.info.clear()
            return to_png(clean).read()
    except (OSError,Image.DecompressionBombError) as exc:
        raise ValueError('题库包的图片损坏或格式不正确') from exc

def pack_name(value):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',value).strip(' .')[:80] or '知序题库'

def pack_manifest(bank,rows):
    raw=dump(dict(format='zhixu-bank',version=1,name=bank,questions=rows)).encode()
    check(len(raw)<=PACK_TEXT,'题库文字超过 32 MB，请分学科导出')
    return raw

def validate_pack(rows):
    check(isinstance(rows,list) and 1<=len(rows)<=20000,'题库包需包含 1 至 20000 道题')
    images=set()
    for n,row in enumerate(rows,1):
        error=f'题库包第 {n} 题数据不完整或格式不正确'
        check(isinstance(row,dict),error)
        for k in ('subject','num','body','type','chapter','topic','answer','analysis','status','knowledge_source'):
            v=row.get(k)
            check(isinstance(v,str) and '\0' not in v and len(v)<=200000,error)
        check(row['subject'] and subjects.clean(row['subject'])==row['subject'] and row['type'] in TYPES,error)
        check(row['status'] in ('已确认','答案待确认','暂无标准答案'),error)
        for k in ('review','generated','question_image','answer_image','attachment'):
            check(type(row.get(k)) is bool,error)
        check(row['body'].strip() or row['question_image'],error)
        check(not row['attachment'] or row['answer_image'],error)
        check(row['status']!='已确认' or row['answer'].strip() or row['answer_image'],error)
        if row['question_image']:images.add(f'images/{2*n-1}.png')
        if row['answer_image']:images.add(f'images/{2*n}.png')
        opts=row.get('edited_options')
        if opts is not None:
            check(row['type'] in TYPES[:2] and isinstance(row.get('edited_stem'),str)
                  and isinstance(opts,list) and 2<=len(opts)<=8
                  and all(isinstance(o,str) and 0<len(o.strip())<=10000 for o in opts),error)
        candidates=row.get('candidates')
        check(isinstance(candidates,list) and len(candidates)<=200 and all(
            isinstance(a,dict) and isinstance(a.get('answer'),str) and isinstance(a.get('analysis'),str)
            for a in candidates),error)
    return images

@app.get('/bank-package/<int:b>')
def export_bank_package(b):
    subject=request.args.get('subject','')
    out=tempfile.SpooledTemporaryFile(max_size=8*1024**2)
    rows=[]
    try:
        with db() as c,zipfile.ZipFile(out,'w') as archive:
            c.execute('begin')
            name=subject or get(c,'banks',b)['name']
            for item in listing(c,b):
                if subject and item['subject']!=subject:continue
                q=load(get(c,'questions',item['id'])['data'])
                src=q.get('source') or {}
                row={k:str(q.get(k) or '') for k in ('num','type','chapter','topic','answer','analysis','status','knowledge_source')}
                row.update(subject=item['subject'] or '未分类',body=extract.display_body(q),
                    review=bool(q.get('review')),generated=bool(q.get('generated')),
                    candidates=[],attachment=bool(src.get('image')),question_image=bool(q.get('crop')),
                    answer_image=bool(src.get('image') or src.get('crop')))
                if 'edited_options' in q:
                    row.update(edited_stem=q['edited_stem'],edited_options=q['edited_options'])
                if q['status']=='答案待确认':
                    row['candidates']=[dict(answer=a.get('answer') or '',analysis=a.get('analysis') or '') for a in q.get('candidates',[])]
                rows.append(row)
                for image_num,part in ((2*len(rows)-1,q),(2*len(rows),src)):
                    if part is src and row['attachment']:
                        check(IMG_NAME.fullmatch(str(src['image'])),'答案图片无效')
                        path=ROOT/'answer_images'/src['image']
                        check(path.is_file(),'有答案图片缺失，请先核对题目')
                        raw=path.read_bytes()
                    elif part.get('crop'):
                        raw=base64.b64decode(crop_image(c,part['file'],part['page'],part['crop']).split(',',1)[1])
                    else:continue
                    archive.writestr(f'images/{image_num}.png',pack_picture(raw))
                    check(out.tell()<PACK_LIMIT,'题库包过大，请分学科导出')
            check(rows,'当前范围没有可导出的题目')
            validate_pack(rows)
            raw=pack_manifest(name,rows)
            check(out.tell()+len(raw)<PACK_LIMIT,'题库包过大，请分学科导出')
            archive.writestr('bank.json',raw,compress_type=zipfile.ZIP_DEFLATED)
        out.seek(0)
        return send_file(out,as_attachment=True,mimetype='application/octet-stream',
                         download_name=pack_name(name)+'.zhixu')
    except Exception:
        out.close()
        raise

def read_pack(z):
    entries=z.infolist()
    check(1<=len(entries)<=40001 and sum(i.file_size for i in entries)<=PACK_LIMIT,'题库包内容过大')
    names={i.filename for i in entries}
    check(len(names)==len(entries) and 'bank.json' in names and z.getinfo('bank.json').file_size<=PACK_TEXT,'题库包目录不正确')
    check(all(i.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) and not (i.flag_bits&1)
              and i.file_size<=PACK_IMAGE for i in entries),'题库包包含不支持的文件')
    data=load(z.read('bank.json'))
    check(isinstance(data,dict) and data.get('format')=='zhixu-bank' and data.get('version')==1,'不支持此版本的题库包')
    name=data.get('name')
    check(isinstance(name,str) and name.strip() and len(name)<=1000 and '\0' not in name,'题库名称无效')
    rows=data.get('questions')
    images=validate_pack(rows)
    pack_manifest(name,rows)  # Check UTF-8 and the normalized size before writing any files.
    check(names==images|{'bank.json'},'题库包的图片缺失或包含多余文件')
    return name,rows,images

def install_pack(archive,rows,name):
    # Rebuild a clean source per subject, with one question page and one answer page.
    groups=defaultdict(list)
    for n,row in enumerate(rows,1):groups[row['subject']].append((n,row))
    with ExitStack() as rollback,db(True) as c:
        b=put(c,'banks',name=name,time=now())
        for subject,items in groups.items():
            path=ROOT/(uuid.uuid4().hex+'.zhixu')
            rollback.callback(path.unlink,missing_ok=True)
            report=dict(package=True,detected=len(items),numbered=len(items),keys=[],issues=[],ai=0,failed=0)
            pending=any(r['review'] or r['status']=='答案待确认' for _,r in items)
            fid=put(c,'files',b=b,name=pack_name(subject)+'.zhixu',path=path.name,subject=subject,subject_reason='题库包',
                    state='待核对' if pending else '已核对',checked=int(not pending),report=dump(report))
            clean=[]
            with zipfile.ZipFile(path,'x') as dest:
                for index,(n,r) in enumerate(items,1):
                    page_no=2*index-1
                    q={k:r[k] for k in ('num','type','body','chapter','topic','answer','analysis','status','review','generated','knowledge_source')}
                    if r.get('edited_options') is not None:
                        q.update(edited_stem=r['edited_stem'],edited_options=r['edited_options'])
                    candidates=[dict(answer=a['answer'],analysis=a['analysis']) for a in r['candidates']]
                    clean.append(dict(q,subject=subject,candidates=candidates,question_image=r['question_image'],
                                      answer_image=r['answer_image'],attachment=r['attachment']))
                    q.update(file=fid,page=page_no,manual=True,package=True,source=None,
                             candidates=[dict(a,file=fid,page=page_no+1,method='题库包候选',uncertain=True) for a in candidates])
                    if r['answer'] or r['analysis'] or r['answer_image']:
                        q['source']=dict(file=fid,page=page_no+1,method='题库包',answer=r['answer'],analysis=r['analysis'],uncertain=False)
                    for off,key in enumerate(('question_image','answer_image')):
                        text=r['body'] if not off else '\n'.join([r['answer'],r['analysis']]+[a['answer'] for a in candidates])
                        put(c,'pages',f=fid,p=page_no+off,txt=text,mode='题库包图片' if r[key] else '题库包文字')
                        if not r[key]:continue
                        raw=pack_picture(archive.read(f'images/{2*n-1+off}.png'))
                        dest.writestr(f'images/{page_no+off}.png',raw)
                        if off and r['attachment']:
                            folder=ROOT/'answer_images'
                            folder.mkdir(exist_ok=True)
                            image=uuid.uuid4().hex+'.png'
                            rollback.callback(remove_answer_image,image)
                            (folder/image).write_bytes(raw)
                            q['source']['image']=image
                        else:(q['source'] if off else q)['crop']=[0,0,1,1]
                    put(c,'questions',b=b,f=fid,data=dump(q))
                dest.writestr('bank.json',pack_manifest(subject,clean),compress_type=zipfile.ZIP_DEFLATED)
            with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
            c.execute('update files set sha256=? where id=?',(digest,fid))
        c.commit()
        rollback.pop_all()
    return dict(b=b,count=len(rows))

@app.post('/upload/bank-package')
def import_bank_package():
    upload=request.files.get('bank')
    check(upload,'请选择 .zhixu 题库包')
    try:
        with zipfile.ZipFile(upload.stream) as archive:
            name,rows,images=read_pack(archive)
            if request.form.get('action')=='preview':
                return dict(name=name,count=len(rows),subjects=dict(Counter(r['subject'] for r in rows)),
                    images=len(images),confirmed=sum(r['status']=='已确认' for r in rows))
            check(request.form.get('action')=='import','请确认导入题库包')
            name=request.form.get('name','').strip()
            check(name and len(name)<=1000 and '\0' not in name,'请输入题库名称')
            return install_pack(archive,rows,name)
    except (zipfile.BadZipFile,UnicodeError,RecursionError,RuntimeError,EOFError,zlib.error,json.JSONDecodeError) as exc:
        raise ValueError('题库包损坏，请重新导出后再试') from exc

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
PRACTICE_SCOPES={
    '全部题目':lambda q:True,'未做题目':lambda q:not q['attempts'],
    '当前错题':lambda q:q['wrong'],'历史错题':lambda q:q['errors'],
    '易错题':lambda q:q['frequent'],'收藏题目':lambda q:q['fav'],
    '不会的题':lambda q:q['focus'],'不熟悉':lambda q:q['level']=='不熟悉',
    '重点复习':lambda q:q['focus'] or q['frequent'],'已掌握':lambda q:q['master']
}

MEMORY_SOURCES={'all':None,'wrong':'wrong','favorites':'fav','focus':'focus',
                'master':'master','frequent':'frequent','history':None,'record':None}

def list_memory_scope(c,d):
    source=d['memory_source']
    check(source in MEMORY_SOURCES,'未知的背题范围')
    b,subject=d.get('b') or None,d.get('subject') or '*'
    if 'previous' in d:
        previous=get(c,'runs',d['previous'])
        check(not previous['deadline'] or previous['done'],'请先交卷再背题')
        if previous['mode']==MEMORY_MODE:
            view=load(previous['memory_view']) if previous['memory_view'] else {}
            check(view.get('source')==source,'请选择相同来源的背题记录')
        else:
            check(source=='record','请选择背题记录')
        b,subject=previous['b'],previous['subject'] or '*'
        ids=[q for q, in c.execute('select q from items where r=? order by n',(previous['id'],))]
    elif source=='history':
        ids=[q for q, in c.execute("""select q from attempt_history join runs on runs.id=r
            where not skipped and (not deadline or done) group by q order by max(at) desc,q""")]
    else:
        ids=d.get('ids')
        check(source!='record' and isinstance(ids,list) and all(type(i)==int for i in ids))
    mark=MEMORY_SOURCES[source]
    available={q['id']:q for q in listing(c,b) if (not mark or q[mark])
               and (subject=='*' or q['subject']==subject)}
    scope=[available[i] for i in dict.fromkeys(ids) if i in available]
    return b,subject,scope,[q for q in scope if q['has_original']]

def practice_scope(c,d):
    mode=d['mode']
    # List shortcuts and older clients still encode their selection in mode.
    if 'scope' in d:
        check(mode in ('普通练习',MEMORY_MODE,'智能复习','模拟考试') and not d.get('memory_source'))
        if mode=='智能复习':
            check(d['scope']=='智能筛选' and d.get('order')=='智能排序')
        else:
            check(isinstance(d['scope'],str) and d['scope'] in PRACTICE_SCOPES,'请选择练习范围')
            check(d.get('order') in ('顺序','乱序'),'请选择题目排序')
    if mode==MEMORY_MODE and d.get('memory_source'):
        return list_memory_scope(c,d)
    b=d['b']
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
    if mode not in ('顺序全量','随机全量','错题优先全量'):
        for key in ('type','chapter','topic','id'):
            if d.get(key):qs=[q for q in qs if q[key]==d[key]]
    scope=qs
    if mode=='智能复习':
        due=now()
        qs=[q for q in scope if q['focus'] or q['frequent'] or (q['attempts'] and q['due']<=due)]
    else:
        key=d.get('scope','当前错题' if mode=='错题重做' else mode)
        if key in PRACTICE_SCOPES:qs=list(filter(PRACTICE_SCOPES[key],scope))
        if mode==MEMORY_MODE:
            # Only count missing original answers within the chosen range.
            scope=qs
            qs=[q for q in scope if q['has_original']]
    return b,subject,scope,qs

def newrun(c,d):
    mode=d['mode']
    # Count type shortcuts inside this scope. Memory keeps the full roster and
    # switches views; graded sessions only store the selected questions.
    memory=mode==MEMORY_MODE
    typed='scope' in d and mode in ('普通练习','智能复习')
    b,subject,scope,qs=practice_scope(c,dict(d,type='') if memory or typed else d)
    if typed:
        type_counts=Counter(q['type'] for q in qs)
        if d.get('type'):
            qs=[q for q in qs if q['type']==d['type']]
            scope=[q for q in scope if q['type']==d['type']]
    selected=(d.get('type') or '') if memory else ''
    if memory:
        check(any(not selected or q['type']==selected for q in qs),'当前范围没有已确认的原文答案，请调整筛选或核对导入报告。')
    if mode=='智能复习' and scope and not qs:
        raise ValueError(f'当前范围共 {len(scope)} 题，没有待复习的题。可切换到「普通练习」。')
    if mode in ('收藏题目','不会的题','已掌握','易错题'):
        check(qs,f'当前范围没有{mode}，请调整筛选条件')
    check(qs,'没有符合条件的题目')
    if d.get('resume_subject') is True:
        check(b==subject_library(c) and b and mode=='顺序全量' and subject!='*')
        previous=c.execute('''select id from runs where b=? and subject=? and mode=? and done=0
                              order by id desc limit 1''',(b,subject,mode)).fetchone()
        # A later import or a manual subject change can invalidate the old roster.
        if previous and {q for q, in c.execute('select q from items where r=?',(previous[0],))}=={q['id'] for q in qs}:
            return dict(r=previous[0])
    deadline=0
    setup=None
    if 'scope' in d:
        setup={k:d[k] for k in ('scope','order','type','chapter','topic') if k in d}
        if typed:setup['type_counts']=type_counts
        if d['order']=='乱序':random.shuffle(qs)
    else:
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
        if setup:setup.update(count=d['count'],minutes=minutes)
        qs=qs[:count]
        deadline=now()+minutes*60
    pos=next(i for i,q in enumerate(qs) if q['type']==selected) if selected else 0
    r=put(c,'runs',b=b,mode=mode,started=now(),deadline=deadline,subject=subject,pos=pos,
          practice_setup=dump(setup) if setup else None,
          memory_view=dump(dict(type=selected,positions={},source=d.get('memory_source',''))) if memory else None,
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

def shuffled_choices(c,run,item,q,data,entering):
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
    # Keep the mapping while answering. Re-entering the question samples uniformly
    # from all safe permutations except the last one, even for two movable options.
    order=load(item['option_order']) if item['option_order'] else []
    if sorted(order)!=movable:
        if c is None:raise ValueError('选项已变更，请重新打开此题')
        order=movable
        entering=True
    if entering:
        previous=order
        while order==previous:
            order=random.sample(movable,len(movable))
        c.execute('update items set option_order=? where r=? and q=?',(dump(order),run['id'],item['q']))
    positions=list(range(len(opts)))
    for dest,src in zip(movable,order):positions[dest]=src
    data['display_options']=[[opts[src][0],opts[dest][0]+'. '+texts[src]] for dest,src in enumerate(positions)]

def tutor_signature(q):
    # Do not invalidate an explanation on a new attempt, bookmark or reshuffle.
    src=q.get('source') or {}
    parts=[q['type'],extract.display_body(q),q.get('crop'),q.get('page') if q.get('crop') else None,
           q['status'],q['answer'],q['analysis'],src.get('image'),src.get('crop')]
    if src.get('crop'):parts.extend([src.get('file'),src.get('page')])
    return hashlib.sha256(dump(parts).encode()).hexdigest()

def tutor_scope(c,r,qid):
    run=get(c,'runs',r)
    item=c.execute('select * from items where r=? and n=? and q=?',(r,run['pos'],qid)).fetchone()
    check(item,'当前题目已变更，请重新打开解析')
    check(not run['deadline'] or run['done'],'请先交卷')
    q=load(get(c,'questions',qid)['data'])
    memory=run['mode']==MEMORY_MODE
    check(has_memory_answer(q) if memory else item['result'] or item['shown'],'请先提交或查看答案')
    return run,item,q

def tutor_options(run,item,q):
    if q['type'] not in TYPES[:2]:return [],{}
    opts=extract.question_options(q)
    display=dict(options=opts)
    shuffled_choices(None,run,item,q,display,False)
    rows=display.get('display_options',opts)
    return [text for _,text in rows],{key:opts[i][0] for i,(key,_) in enumerate(rows)}

def tutor_question(c,item,q,options,mapping,vision):
    # A submitted result can contain a historical copy of the reference answer.
    ref=disclosed(c,q)
    data=dict(题型=q['type'],题干=q['body'],答案状态=ref['status'],
              原题参考答案=ref['answer'],原解析=ref['analysis'])
    if options:
        opts=extract.question_options(q)
        data.update(题干=extract.option_fields(q)[0],当前选项=options,原题到当前=mapping)
        letters=grade.choice_key(ref['answer'],opts)
        if letters and set(letters)<=mapping.keys():
            data['当前参考答案']=''.join(sorted(mapping[k] for k in letters))
    pics={}
    if q.get('crop'):pics['题图']=crop_image(c,q['file'],q['page'],q['crop'])
    if ref.get('image'):
        image=ref['image']
        if image.startswith('/answer-image/'):image=answer_image_data_uri(image.split('/')[-1])
        if image:pics['参考答案图']=image
    if item['result']:
        value=load(item['draft'])
        if isinstance(value,str) and value.startswith('data:image/png;base64,'):
            pics['作答图']=value
        elif value:
            if '原题到当前' in data:
                value=''.join(sorted(data['原题到当前'].get(k,k) for k in value))
            data['已提交作答']=value
    if pics:
        if vision:data['附图顺序']=list(pics)
        else:
            check(data['题干'].strip(),'本题需要图片识别，请先连接支持图片的模型')
            data['未附图片']=list(pics)
            pics.clear()
    check(len(dump(data))<=48000,'本题内容过长，请从「AI 助手」分段提问')
    return data,list(pics.values())

def tutor_labels(text,mapping):
    # Only translate explicit option markers; leave formulae, code and words intact.
    return re.sub(r'【([A-H])】',lambda m:'【'+mapping.get(m[1],m[1])+'】',text) if mapping else text

def tutor_attempt(item):
    return hashlib.sha256(item['draft'].encode()).hexdigest() if item['result'] else ''

def cached_explanation(saved,item,mapping):
    answer=saved['answer']
    if saved.get('mistake') and saved['attempt']==tutor_attempt(item):
        answer+='\n\n错因分析\n'+saved['mistake']
    return tutor_labels(answer,mapping)

def question_chat(d,message,turns):
    qid=d['q']
    refresh=d.get('refresh') is True
    check(not refresh or not message)
    check(message or not turns)
    with db() as c:
        run,item,q=tutor_scope(c,d['r'],qid)
        signature=tutor_signature(q)
        check(d.get('signature',signature)==signature,'本题已修改，请重新打开题目')
        options,mapping=tutor_options(run,item,q)
        row=c.execute('select signature,data from ai_explanations where q=?',(qid,)).fetchone()
        explanation=''
        if row and row['signature']==signature:
            explanation=cached_explanation(load(row['data']),item,mapping)
        if not message and not refresh and row:
            if not explanation:return dict(stale=True)
            return dict(answer=explanation,cached=True)
        check(not message or explanation,'本题解析已过期，请重新解析')
        check(engine.current,'请先连接模型，再使用 AI 解题')
        selection=d.get('options')
        vision=engine.assistant_options(selection)['vision'] if selection else engine.current.get('vision')
        question,pics=tutor_question(c,item,q,options,mapping,vision)
    if message:
        question['首次解答']=explanation
        return engine.tutor(question,message,turns,pics,d.get('options'))

    # Keep the connection and write transaction out of the network request.
    result=engine.tutor(question,'',[],pics,d.get('options'))
    original={v:k for k,v in mapping.items()}
    saved=dict(answer=tutor_labels(result['answer'],original))
    if result.get('mistake') and item['result']:
        saved.update(mistake=tutor_labels(result['mistake'],original),attempt=tutor_attempt(item))
    with db(True) as c:
        latest=load(get(c,'questions',qid)['data'])
        check(tutor_signature(latest)==signature,'解题期间题目已修改，请重新打开题目')
        c.execute('insert or replace into ai_explanations(q,signature,data) values(?,?,?)',
                  (qid,signature,dump(saved)))
    return dict(answer=cached_explanation(saved,item,mapping),cached=False)

def ai_chat(d):
    check(isinstance(d,dict))
    message,turns=d.get('message',''),d.get('turns',[])
    check(isinstance(message,str) and len(message)<=4000,'提问不能超过 4000 字')
    message=message.strip()
    check(isinstance(turns,list) and len(turns)<=12)
    for turn in turns:
        check(isinstance(turn,dict) and turn.keys()=={'question','answer'} and
              isinstance(turn['question'],str) and len(turn['question'])<=4000 and
              isinstance(turn['answer'],str) and 0<len(turn['answer'])<=16000,'问答内容无效')
    if 'r' in d or 'q' in d:
        check(type(d.get('r')) is int and type(d.get('q')) is int)
        # Concurrent opens of the same question share the first successful result.
        with locks[('tutor',d['q'])]:
            return question_chat(d,message,turns)
    check(message,'请输入问题')
    check(engine.current,'请先在「连接 AI」配置模型')
    return engine.tutor(None,message,turns,options=d.get('options'))

def memory_roster(c,run):
    return allrows(c,"""select n,q,seen,json_extract(data,'$.type') type
        from items join questions on questions.id=items.q where r=? order by n""",run['id'])

def memory_window(c,run,d):
    # Durable positions use question IDs so deletion and undo can renumber items.
    # Only the visible question numbers cross the session API.
    rows=memory_roster(c,run)
    check(rows,'本轮已没有可背的题目')
    view=load(run['memory_view']) if run['memory_view'] else dict(type='',positions={})
    previous_type=view['type']
    counts=defaultdict(int)
    for row in rows:counts[row['type']]+=1
    current=rows[run['pos']]
    switching=d.get('op')=='memory-type'
    if switching:
        selected=d.get('type')
        # Older single-type sessions stored only their original questions.
        # Extend those only when explicitly switching, keeping every old index.
        if not run['memory_view'] and not run['done'] and len(counts)==1:
            view['type']=current['type']
            available=practice_scope(c,dict(b=run['b'],subject=run['subject'],mode=MEMORY_MODE))[3]
            extra=[q for q in available if q['type']!=current['type']]
            c.executemany('insert into items(r,n,q) values (?,?,?)',
                          ((run['id'],i,q['id']) for i,q in enumerate(extra,len(rows))))
            for i,q in enumerate(extra,len(rows)):
                rows.append(dict(n=i,q=q['id'],type=q['type'],seen=0))
                counts[q['type']]+=1
        check(isinstance(selected,str) and (not selected or selected in counts),'当前范围没有可背的该题型')
        view['positions'][view['type']]=current['q']
        view['type']=selected
    elif view['type'] and view['type'] not in counts:
        view['type']=''
    if switching or view['type']!=previous_type:
        c.execute('update runs set memory_view=? where id=?',(dump(view),run['id']))
    selected=view['type']
    visible=[row for row in rows if not selected or row['type']==selected]
    if not switching and 'n' in d:
        index=int(d['n'])
        check(0<=index<len(visible))
    else:
        target=view['positions'].get(selected) if switching else current['q']
        index=next((i for i,row in enumerate(visible) if row['q']==target),None)
        if index is None:
            index=next((i for i,row in enumerate(visible) if not row['seen']),0)
    return visible,index,selected,dict(counts)

def run_history(c):
    runs=allrows(c,"""select runs.*,count(n) total,case when mode=? then sum(seen) else count(at) end completed
        from runs join items on r=id group by id order by id desc""",MEMORY_MODE)
    for run in runs:
        if run['practice_setup']:run['practice_setup']=load(run['practice_setup'])
        view=run.pop('memory_view',None)
        info=load(view) if view else {}
        if info.get('source'):run['memory_source']=info['source']
        selected=info.get('type','')
        if not selected:continue
        rows=[row for row in memory_roster(c,run) if row['type']==selected]
        if rows:
            pos=next((i for i,row in enumerate(rows) if row['n']==run['pos']),0)
            run.update(memory_type=selected,pos=pos,total=len(rows),completed=sum(row['seen'] for row in rows))
    return runs

def session(d):
    r=int(d['r'])
    with locks[r],db() as c:
        run=get(c,'runs',r)
        exam=bool(run['deadline'])
        memory=run['mode']==MEMORY_MODE
        op=d.get('op','read')
        if memory:
            check(op in ('read','end-practice','shuffle-options','memory-type'),'背题模式仅记录浏览进度')
            visible,index,selected,counts=memory_window(c,run,d)
            n=visible[index]['n']
        else:
            check(op!='memory-type','仅背题模式可切换背题范围')
            n=int(d.get('n',run['pos']))
        def item():return allrows(c,'select * from items where r=? and n=?',r,n)[0]
        count=c.execute('select count(*) from items where r=?',(r,)).fetchone()[0]
        check(0<=n<count)
        i=item()
        if op in ('draft','submit','end-practice','reset-item') and d.get('q') is not None:
            check(i['q']==d['q'],'练习中的题目已变更，请重新打开本轮练习')
        entering=(op in ('read','memory-type') and n!=run['pos']) or op=='reset-run'
        rec=get(c,'questions',i['q'])
        q=load(rec['data'])
        expired=exam and now()>=run['deadline']
        if not exam and op=='reset-item':
            if i['result'] and i['at'] is not None:
                put(c,'prior_attempts',r=r,q=i['q'],draft=i['draft'],result=i['result'],at=i['at'])
            # Reopen the submitted draft in place, preserving its option mapping.
            c.execute("update items set shown=0,result=null,at=null where r=? and n=?",(r,n))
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
                if not d['enabled']:c.execute('update items set option_order=null where r=?',(r,))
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
                entering=ordered[n]['q']!=cur_qid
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
            nav=[dict(nav[row['n']],n=j) for j,row in enumerate(visible)]
            if run['memory_view']:run['memory_source']=load(run['memory_view']).get('source','')
            run.update(pos=index,memory_type=selected,memory_counts=counts,
                       legacy_memory=not run['memory_view'] and not run['done'] and len(counts)==1)
            # An answer may have been edited or unconfirmed since this list was saved.
            ref=disclosed(c,q) if has_memory_answer(q) else None
        else:
            ref=result or (disclosed(c,q) if i['shown'] and not exam else None)
        shuffled_choices(c,run,i,q,data,entering)
        if ref:data['tutor_signature']=tutor_signature(q)
        if ref and q['type'] in TYPES[:2]:
            ref['letters']=grade.choice_key(ref['answer'],data['options'])
        if ref and q['type']==TYPES[2]:
            truth=extract.truth_value(ref['answer'])
            if truth is not None:ref['letters']='正确' if truth else '错误'
        if run['practice_setup']:run['practice_setup']=load(run['practice_setup'])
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
        if not rows or report.get('detected',0)>len(rows)+len(report.get('excluded',[]))+report.get('deleted_count',0) or report.get('failed'):
            result['remaining'].append(dict(file=fid,reason='请检查识别数量或解析提示'))
        if len(result['remaining'])==before:
            report['batch_checked']=True
            c.execute("update files set checked=1,state='已核对',report=? where id=?",(dump(report),fid))
            result['checked']+=1
    return result

def archive_deletion(c,b,kind,title,ids,files=()):
    """Keep the rows lost to cascades in the very same transaction as the deletion."""
    bank=get(c,'banks',b)
    selected=' in (select value from json_each(?))'
    saved=dict(questions=allrows(c,'select * from questions where id'+selected,ids),
               ai_explanations=allrows(c,'select * from ai_explanations where q'+selected,ids),
               last_edit=allrows(c,'select * from last_edit where q'+selected,ids),
               merged=allrows(c,'select * from merged where q'+selected+' or kept'+selected,ids,ids),
               items=allrows(c,'select * from items where q'+selected+' order by r,n',ids),
               prior_attempts=allrows(c,'select * from prior_attempts where q'+selected+' order by id',ids))
    if kind=='bank':saved['banks']=[bank]
    if files:
        saved['files']=files
        saved['pages']=allrows(c,'select * from pages where f'+selected,dump([f['id'] for f in files]))
    runs=dump(sorted({i['r'] for i in saved['items']}))
    saved['runs']=allrows(c,'select * from runs where id'+selected+' or b=?',runs,b if kind=='bank' else None)
    check(not any(r['deadline'] and not r['done'] for r in saved['runs']),'含有正在进行的模拟考试，请交卷后再删除')
    # Neighbours keep restored items in order even if several batches are undone out of order.
    order=defaultdict(list)
    for r,q in c.execute('select r,q from items where r'+selected+' order by r,n',(runs,)):
        order[str(r)].append(q)
    saved['order']=order
    return put(c,'recycle',b=b,kind=kind,title=title,name=bank['name'],amount=len(saved['questions']),
               created=now(),data=dump(saved))

def trash_container(c,b,fid=None):
    whole=fid is None
    files=allrows(c,'select * from files where b=?',b) if whole else [get(c,'files',fid)]
    check(all(f['state'] in ('已核对','待核对','解析失败') for f in files),'资料正在处理，请完成后重试')
    ids=dump([q for q, in c.execute('select id from questions where b=? and (? is null or f=?)',(b,fid,fid))])
    trash_id=archive_deletion(c,b,'bank' if whole else 'file','整个题库' if whole else '资料 · '+files[0]['name'],ids,files)
    if whole:
        affected=mixed_runs(c,b)
        c.execute('delete from banks where id=?',(b,))
    else:
        affected=[r for r, in c.execute('select distinct r from items where q in (select id from questions where f=?)',(fid,))]
        c.execute('delete from files where id=?',(fid,))
        match(c,b)
    compact_runs(c,affected)
    return dict(b=b,trashId=trash_id)

def restore_runs(c,saved):
    by_run=defaultdict(dict)
    for item in saved['items']:by_run[item['r']][item['q']]=item
    for run in saved['runs']:
        rid=run['id']
        live=c.execute('select * from runs where id=?',(rid,)).fetchone()
        if not live:put(c,'runs',**run)
        existing=[q for q, in c.execute('select q from items where r=? order by n',(rid,))]
        current=existing[live['pos']] if live and 0<=live['pos']<len(existing) else None
        missing=by_run[rid]
        original=saved['order'].get(str(rid),[])
        # Preserve any later reordering, draft edits, completions and position on the live run.
        following=defaultdict(list)
        anchor=None
        remaining=set(existing)
        for q in original:
            if q in remaining:anchor=q
            elif q in missing:following[anchor].append(q)
        order=following[None]
        for q in existing:
            order.append(q)
            order.extend(following[q])
        c.execute('update items set n=-n-1 where r=?',(rid,))
        for n,q in enumerate(order):
            if q in missing:put(c,'items',**{**missing[q],'n':n})
            else:c.execute('update items set n=? where r=? and q=?',(n,rid,q))
        if order:
            pos=order.index(current) if current is not None else min(run['pos'],len(order)-1)
            c.execute('update runs set pos=? where id=?',(pos,rid))
    for attempt in saved['prior_attempts']:
        # This table does not use AUTOINCREMENT. A later attempt can own the old ID.
        attempt.pop('id')
        put(c,'prior_attempts',**attempt)

def restore_deletion(c,entry):
    saved=load(entry['data'])
    b=entry['b']
    if entry['kind']!='bank':
        check(c.execute('select 1 from banks where id=?',(b,)).fetchone(),'请先在回收站恢复原题库')
    if entry['kind'] not in ('bank','file'):
        removed=defaultdict(list)
        for row in saved['questions']:removed[row['f']].append(deletion_key(load(row['data'])))
        for fid,keys in removed.items():
            f=c.execute('select * from files where id=? and b=?',(fid,b)).fetchone()
            check(f,'请先在回收站恢复原资料')
            check(f['state'] in ('已核对','待核对','解析失败'),'资料正在处理，请完成后重试')
            report=load(f['report'])
            counts=report.get('deleted_keys',{})
            for key in keys:
                if counts.get(key,0)>1:counts[key]-=1
                else:counts.pop(key,None)
            report['deleted_count']=max(0,report.get('deleted_count',0)-len(keys))
            c.execute('update files set report=? where id=?',(dump(report),fid))
    # A bank may have been merged into another one since this entry was created.
    for table in ('banks','files','pages','questions','last_edit','ai_explanations'):
        for row in saved.get(table,[]):
            if row.get('b') is not None:row['b']=b
            put(c,table,**row)
    for run in saved['runs']:
        if run['b'] is not None:run['b']=b
    for link in saved['merged']:
        c.execute('''insert or ignore into merged(q,kept) select ?,?
                     where exists(select 1 from questions where id=?)
                     and exists(select 1 from questions where id=?)''',(link['q'],link['kept'])*2)
    restore_runs(c,saved)
    if entry['kind']=='file':match(c,b)
    c.execute('delete from recycle where id=?',(entry['id'],))
    return dict(b=b,restored=entry['amount'])

def purge_deletion(c,entry):
    saved=load(entry['data'])
    files={f['id'] for f in saved.get('files',[])}
    def pictures(payload):
        return {img for t in ('questions','last_edit') for row in payload[t]
                if (img:=(load(row['data']).get('source') or {}).get('image')) and IMG_NAME.fullmatch(str(img))}
    images=pictures(saved)
    if entry['kind']=='bank':
        check(not c.execute('select 1 from recycle where b=? and id!=?',(entry['b'],entry['id'])).fetchone(),
              '该题库还有单独删除的资料或题目。请先处理这些记录，或恢复题库。')
    if files or images:
        for b,data in c.execute('select b,data from recycle where id!=?',(entry['id'],)):
            if not images and (not files or b!=entry['b']):continue
            other=load(data)
            check(not any(q['f'] in files for q in other['questions']),'这份资料还有单独删除的题目。请先处理这些记录，或恢复资料。')
            if images:images.difference_update(pictures(other))
    if images:
        images.difference_update(r[0] for r in c.execute("""select json_extract(data,'$.source.image') from questions
            union select json_extract(data,'$.source.image') from last_edit"""))
    # Only app-created copies in the local data directory may be removed.
    paths=set()
    for f in saved.get('files',[]):
        if not re.fullmatch(r'[a-f0-9]{32}\.[a-z0-9]+',f['path']):continue
        path=ROOT/f['path']
        if not c.execute('select 1 from files where path=?',(path.name,)).fetchone():
            paths.update((path,path.with_suffix('.pdf')))
    c.execute('delete from recycle where id=?',(entry['id'],))
    c.commit()
    failed=False
    for path in paths|{ROOT/'answer_images'/name for name in images}:
        try:path.unlink(missing_ok=True)
        except OSError as exc:
            diagnostics.record(logging.WARNING,'recycle file cleanup failed',exc)
            failed=True
    return dict(cleanupFailed=failed)

def delete_questions(c,d):
    """Preview and commit use the same bank-scoped selection under a write lock."""
    b,kind=d.get('b'),d.get('kind')
    check(type(b) is int and b>0 and kind in ('question','subject','type','selected'),'请选择要删除的范围')
    name=get(c,'banks',b)['name']
    subject,ty,qid=d.get('subject'),d.get('type'),d.get('id')
    check(d.get('action') in ('preview','delete'))
    query="""select q.id,q.f,q.data,f.name,f.state,m.kept,coalesce(nullif(q.subject_override,''),f.subject) subject
        from questions q join files f on f.id=q.f left join merged m on m.q=q.id
        where q.b=? and f.b=q.b """
    if kind=='selected':
        chosen=d.get('ids')
        check(subject is None and ty is None and qid is None)
        check(isinstance(chosen,list) and chosen and all(type(i) is int and i>0 for i in chosen)
              and len(chosen)==len(set(chosen)),'请勾选要删除的题目')
        rows=allrows(c,query+'and m.q is null and q.id in (select value from json_each(?)) order by q.id',b,dump(chosen))
        check(len(rows)==len(chosen),'部分题目已变化或不属于当前题库，请刷新后重新勾选')
        title='勾选的题目'
    else:
        check('ids' not in d)
        check(isinstance(subject,str) and subject.strip() and subject!='*','请选择具体学科')
        check((kind=='subject' and ty is None) or (kind!='subject' and ty in TYPES),'请选择具体题型')
        check((kind=='question' and type(qid) is int and qid>0) or (kind!='question' and qid is None))
        rows=allrows(c,query+"""and coalesce(nullif(q.subject_override,''),f.subject)=?
            and (? is null or json_extract(q.data,'$.type')=?)
            and (? is null or (q.id=? and m.q is null)) order by q.id""",b,subject,ty,ty,qid,qid)
        title=subject+' · '+(ty or '整门学科')
    check(rows,'没有符合条件的题目，请刷新题库')
    check(all(r['state'] in ('已核对','待核对','解析失败') for r in rows),'相关资料正在处理，请完成后重试')
    ids=dump([r['id'] for r in rows])
    affected=allrows(c,"""select distinct r.id,r.done,r.deadline from items i join runs r on r.id=i.r
        where i.q in (select value from json_each(?))""",ids)
    check(not any(r['deadline'] and not r['done'] for r in affected),'所选题目正在模拟考试中，请交卷后再删除')
    attempts=c.execute('select count(*) from attempt_history where q in (select value from json_each(?))',(ids,)).fetchone()[0]
    restored=c.execute("""select count(*) from merged where kept in (select value from json_each(?))
        and q not in (select value from json_each(?))""",(ids,ids)).fetchone()[0]
    signature=hashlib.sha256(dump([b,name,kind,subject,ty,attempts,restored,sorted(r['id'] for r in affected)]).encode())
    for row in rows:signature.update(dump([row['id'],row['subject'],row['data'],row['kept']]).encode())
    if d['action']=='preview':
        samples=[]
        for r in (rows if kind=='selected' else rows[:8]):
            q=load(r['data'])
            samples.append(dict(id=r['id'],subject=r['subject'],body=extract.display_body(q)[:160],file=r['name'],page=q.get('page',1),type=q['type']))
        return dict(token=signature.hexdigest(),name=name,count=len(rows),attempts=attempts,samples=samples,
                    runs=len(affected),copies=sum(r['kept'] is not None for r in rows),restored=restored)
    check(d.get('token')==signature.hexdigest(),'题目或作答记录已变化，请重新预览后再删除')
    if kind in ('question','selected'):
        first=extract.display_body(load(rows[0]['data'])).strip().replace('\n',' ')
        if first:title+=' · '+first[:24]+('…' if len(first)>24 or len(rows)>1 else '')
    trash_id=archive_deletion(c,b,kind,title,ids)
    removed=defaultdict(list)
    for row in rows:removed[row['f']].append(deletion_key(load(row['data'])))
    for fid,keys in removed.items():
        report=load(get(c,'files',fid)['report'])
        counts=report.setdefault('deleted_keys',{})
        for key in keys:counts[key]=counts.get(key,0)+1
        report['deleted_count']=report.get('deleted_count',0)+len(keys)
        c.execute('update files set report=? where id=?',(dump(report),fid))
    count=c.execute('delete from questions where b=? and id in (select value from json_each(?))',(b,ids)).rowcount
    check(count==len(rows),'题目数量已变化，已取消删除')
    compact_runs(c,[r['id'] for r in affected])
    return dict(deleted=count,trashId=trash_id)

LAYOUT_KEYS={'prev','number','next','fav','master','focus','source','edit','options','review','reveal','submit'}

def save_practice_layout(c,layout):
    if layout is None:
        c.execute('delete from practice_layout where id=1')
    else:
        check(isinstance(layout,list) and len(layout)==4 and all(isinstance(row,list) for row in layout))
        keys=[key for row in layout for key in row]
        check(len(keys)==len(LAYOUT_KEYS) and all(isinstance(k,str) for k in keys)
              and set(keys)==LAYOUT_KEYS,'布局中的按钮缺失或重复，请恢复默认后重试')
        c.execute('insert or replace into practice_layout(id,layout) values(1,?)',(dump(layout),))
    return dict(layout=layout)

SHORTCUTS={
    'prev':('上一题','ArrowLeft'),'next':('下一题','ArrowRight'),
    'up':('答题卡上一行','ArrowUp'),'down':('答题卡下一行','ArrowDown'),
    'submit':('提交 / 继续','Enter'),'text':('文字题提交','Ctrl+Enter'),
    'reveal':('显示 / 隐藏答案','V'),'retry':('重做本题','R'),
    'pickPrev':('定位上一选项','Shift+ArrowUp'),'pickNext':('定位下一选项','Shift+ArrowDown'),
    'fav':('收藏','S'),'focus':('标记不会','J'),'master':('标记已掌握','M'),
    'true':('判断正确','T'),'false':('判断错误','F'),
    **{'choice'+letter:('选项 '+letter,letter) for letter in 'ABCDEFGH'}
}
def save_shortcuts(c,keys):
    check(isinstance(keys,dict) and keys.keys()==SHORTCUTS.keys(),'快捷键列表有变，请重新打开设置')
    used={}
    for action,key in keys.items():
        check(isinstance(key,str) and len(key)<=30 and re.fullmatch(
            r'(?:Shift\+)?(?:[A-Z0-9]|Arrow(?:Left|Right|Up|Down)|PageUp|PageDown|Home|End|Enter|F[2489])|Ctrl\+(?:Shift\+)?(?:Enter|Arrow(?:Left|Right|Up|Down))',key)
            and key not in '12345678YN','此快捷键不可用')
        if action=='text':
            check(key.startswith('Ctrl+') or re.fullmatch(r'(Shift\+)?F[2489]',key),'请使用 Ctrl 组合键或功能键')
        # Choice letters and true/false aliases never operate on the same question.
        scopes=('choice',) if action.startswith('choice') else ('judge',) if action in ('true','false') else ('choice','judge')
        for scope in scopes:
            check((scope,key) not in used,'快捷键冲突，请重新设置')
            used[scope,key]=action
    changed={name:key for name,key in keys.items() if key!=SHORTCUTS[name][1]}
    c.execute('insert or replace into practice_shortcuts(id,bindings) values(1,?)',(dump(changed),))
    return dict(shortcuts=keys)

def start_voice_typing():
    """Open the Windows dictation panel only in the foreground desktop host."""
    if os.name!='nt' or os.getenv('STUDY_WINDOW')!='1':return False
    import ctypes as ct
    import win32api,win32gui,win32process,win32con as vk
    # The INPUT union must be aligned and large enough for MOUSEINPUT.
    class Keyboard(ct.Structure):
        _fields_=[('key',ct.c_ushort),('scan',ct.c_ushort),('flags',ct.c_uint),
                  ('time',ct.c_uint),('extra',ct.c_size_t)]
    class Payload(ct.Union):
        _fields_=[('keyboard',Keyboard),('mouse',ct.c_char*(32 if ct.sizeof(ct.c_void_p)==8 else 24))]
    class Input(ct.Structure):
        _fields_=[('kind',ct.c_uint),('data',Payload)]
    def press(key,flags=0):return Input(1,Payload(keyboard=Keyboard(key,0,flags)))
    keys=(Input*4)(press(vk.VK_LWIN),press(ord('H')),
                   press(ord('H'),vk.KEYEVENTF_KEYUP),press(vk.VK_LWIN,vk.KEYEVENTF_KEYUP))
    mods=(vk.VK_CONTROL,vk.VK_MENU,vk.VK_SHIFT,vk.VK_LWIN,vk.VK_RWIN,ord('H'))
    if any(win32api.GetAsyncKeyState(key)&0x8000 for key in mods):return False
    hwnd=win32gui.GetForegroundWindow()
    if not hwnd or win32process.GetWindowThreadProcessId(hwnd)[1]!=os.getppid():return False
    return ct.windll.user32.SendInput(len(keys),keys,ct.sizeof(Input))==len(keys)

@app.post('/api/<op>')
def api(op):
    d=request.get_json()
    if op=='voice-typing':
        if request.headers.get('Sec-Fetch-Site')!='same-origin':abort(403)
        return dict(opened=start_voice_typing())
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
        return dict(total=len(scope),available=len(qs),attempted=sum(bool(q['attempts']) for q in scope),split_setup=True)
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
        with db() as c:known=subject_names(c,subject_library(c) if d.get('destination')=='subjects' else d.get('b'))
        return dict(labels=[subjects.infer(name,known=known)[0] for name in d['names']])
    if op=='ai-timeouts':return engine.save_timeouts(d)
    if op=='connection':return engine.configure(d)
    if op=='assistant-options':return engine.assistant_options(d)
    if op=='ai-chat':return ai_chat(d)
    if op=='region-text':return extract_region(d)
    if op=='suggest':
        with db() as c:
            q=load(get(c,'questions',d['id'])['data'])
        return engine.suggest(q)
    if op=='session':return session(d)
    if op=='repair':
        with db() as c:check(not get(c,'files',d['f'])['path'].endswith('.zhixu'),'题库包无需重新解析')
        with locks[('repair',d['f'])]:
            return repair_questions(d['f'])
    with db(op not in ['state','page','report','history','detail']) as c:
        if op=='practice-shortcuts':
            return save_shortcuts(c,d.get('shortcuts'))
        if op=='practice-layout':
            check('layout' in d)
            return save_practice_layout(c,d['layout'])
        if op=='state':
            layout=c.execute('select layout from practice_layout where id=1').fetchone()
            bindings=c.execute('select bindings from practice_shortcuts where id=1').fetchone()
            overrides=load(bindings[0]) if bindings else {}
            return dict(banks=allrows(c,'select * from banks order by id desc'),
                shortcutDefaults=SHORTCUTS,shortcuts={k:overrides.get(k,v[1]) for k,v in SHORTCUTS.items()},
                practiceLayout=load(layout[0]) if layout else None,
                subjectLibrary=subject_library(c),
                trash=allrows(c,'select id,b,kind,name,title,amount,created from recycle order by id desc'),
                files=allrows(c,'select id,name,b,state,checked,subject,subject_reason,(select count(*) from pages where f=files.id) as total from files order by id desc'),
                questions=listing(c),types=TYPES,
                runs=run_history(c),
                history=allrows(c,"select r,n,q,at,score,prior from attempt_history order by at desc,r desc,n,prior=0 desc,prior desc"),
                connection=engine.public(),remote=bool(engine.current),vision=bool(engine.current.get('vision')),
                log_path=diagnostics.log_path(),support=diagnostics.background_issue())
        if op=='restore-deletion':return restore_deletion(c,get(c,'recycle',d['id']))
        if op=='purge-deletion':
            check(d.get('permanent') is True)
            return purge_deletion(c,get(c,'recycle',d['id']))
        if op=='delete-questions':return delete_questions(c,d)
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
            if act in ('rename','merge','delete'):
                check(not get(c,'banks',b)['subject_library'],'请按学科管理，不能操作整个学科列表')
            if act in ('new','rename'):
                name=d['name'].strip()
                check(name,'请输入题库名称')
                if act=='new':b=put(c,'banks',name=name,time=now())
                else:c.execute('update banks set name=? where id=?',(name,b))
            if act=='merge':
                dest=d['dest']
                check(dest!=b)
                check(not get(c,'banks',dest)['subject_library'],'请选择普通题库作为合并目标')
                for table in ['files','questions','runs','recycle']:c.execute('update '+table+' set b=? where b=?',(dest,b))
                c.execute('delete from banks where id=?',(b,))
                match(c,dest)
                b=dest
            if act=='delete':return trash_container(c,b)
            return dict(b=b)
        if op=='page':
            pg=page(c,d['f'],d['p'])
            path=ROOT/get(c,'files',d['f'])['path']
            pg['visual']=pg['mode']=='题库包图片' or path.suffix in ['.jpg','.png','.jpeg'] or path.with_suffix('.pdf').exists()
            return pg
        if op=='report':
            f=get(c,'files',d['f'])
            report=load(f['report'])
            if report.get('package'):
                report['health']=[dict(id=row['id'],reasons=reasons,retry=False) for row in
                  allrows(c,'select id,data from questions where f=?',f['id']) if (reasons:=health(load(row['data'])))]
            elif f['state'] in ('待核对','已核对'):report['health']=inspect_questions(c,f)[0]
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
            check(not f['path'].endswith('.zhixu'),'题库包已直接导入，无需重新解析')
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
            return trash_container(c,f['b'],f['id'])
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

