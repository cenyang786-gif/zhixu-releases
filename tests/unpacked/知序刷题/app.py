import os,random,io,base64,uuid,threading,traceback,sys,hashlib
from collections import defaultdict
from urllib.parse import urlparse
from flask import Flask,request,send_file,abort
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
def invalid(e):return dict(error=str(e)),400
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
def home():return app.send_static_file('index.html')
@app.post('/upload')
def upload():
    files=request.files.getlist('files')
    check(files,'请选择文件')
    for f in files:check(Path(f.filename).suffix.lower()[1:] in documents.FORMATS,'不支持该文件格式')
    with db(True) as c:
        b=int(request.form.get("b") or 0)
        if not b:b=put(c,'banks',name=request.form.get('name','').strip() or Path(files[0].filename).stem,time=now())
        get(c,'banks',b)
        ids=[]
        for f in files:
            path=uuid.uuid4().hex+Path(f.filename).suffix.lower()
            f.save(ROOT/path)
            ids.append(put(c,'files',b=b,name=Path(f.filename).name,path=path,state='排队中'))
    for i in ids:pool.submit(import_file,i)
    return dict(b=b,ids=ids)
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
    result=dict(answer=q['answer'],analysis=q['analysis'],source=src,status=q['status'])
    if src and src.get('crop'):result['image']=crop_image(c,src['file'],src['page'],src['crop'])
    return result
def verify(c,d):
    f=get(c,'files',d['f'])
    b=f['b']
    i=d.get('id')
    if i:
        row=get(c,'questions',i)
        check(row['f']==f['id'])
        q=load(row['data'])
    else:q=dict(file=f['id'],candidates=[])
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
        if txt and (not i or txt!=q.get(key) or (key!='body' and (file,p)!=((q.get('source') or {}).get('file'),(q.get('source') or {}).get('page'))) or (key=='body' and q.get('page')!=p)):
            pages=allrows(c,'select txt from pages where f=? and p>=? order by p',file,p)
            raw='\n'.join(r['txt'] for r in pages)
            check(pages and 0<=raw.find(txt)<len(pages[0]['txt']),'文字必须逐字取自所选原文页，请在原文中选取')
    for k in ['page','num','body','type','chapter','topic','crop']:q[k]=d.get(k)
    check(q['body'].strip() or q['crop'],'请选取原题')
    if q['crop']:crop_image(c,f['id'],q['page'],q['crop'])
    if d.get('acrop'):crop_image(c,d['af'],d['ap'],d['acrop'])
    a=dict(file=d['af'],page=d['ap'],answer=d['answer'],analysis=d['analysis'],crop=d.get('acrop'),method='人工核对原文',uncertain=False)
    has=bool(a['answer'].strip() or a['crop'])
    q.update(source=a if has else None,answer=a['answer'],analysis=a['analysis'],manual=True,
        audited=[x['id'] for x in allrows(c,'select id from files where b=?',b)],review=False,status='已确认' if has else '暂无标准答案')
    if i:setq(c,i,q)
    else:put(c,'questions',b=b,f=f['id'],data=dump(q))
    c.execute("update files set state='待核对',checked=0 where id=?",(f['id'],))
    match(c,b)
    return {}

def newrun(c,d):
    b=d['b']
    get(c,'banks',b)
    mode=d['mode']
    qs=listing(c,b)
    filters={'未做题目':lambda q:not q['attempts'],'错题重做':lambda q:q['wrong'],'历史错题':lambda q:q['errors'],
        '收藏题目':lambda q:q['fav'],'不熟悉':lambda q:q['level']=='不熟悉','重点复习':lambda q:q['focus'],
        '智能复习':lambda q:q['focus'] or (q['attempts'] and q['due']<=now())}
    if mode in filters:qs=list(filter(filters[mode],qs))
    if mode not in ('顺序全量','随机全量','错题优先全量'):
        for key in ('type','chapter','topic','id'):
            if d.get(key):qs=[q for q in qs if q[key]==d[key]]
    check(qs,'没有符合条件的题目')
    deadline=0
    if mode=='随机全量' or (d.get('random') and '全量' not in mode):random.shuffle(qs)
    if mode=='错题优先全量':qs.sort(key=lambda q:-q['wrong'])
    if mode=='智能复习':
        qs.sort(key=lambda q:(-q['focus'],-q['wrong'],q['due']))
    if mode=='模拟考试':
        count=int(d['count'] or len(qs))
        minutes=int(d['minutes'])
        check(0<count<=len(qs) and 0<minutes<=1440,f'范围内共 {len(qs)} 题，请核对题量和时长')
        qs=qs[:count]
        deadline=now()+minutes*60
    r=put(c,'runs',b=b,mode=mode,started=now(),deadline=deadline)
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
        c.execute('update questions set streak=?,master=?,due=? where id=?',(s,int(s>=3),now()+86400*min(60,2**min(s-1,6)),qid))

def assess(c,i,q,exam):
    user=load(i['draft'])
    missing=not user or isinstance(user,list) and not any(user)
    if missing and not exam:raise ValueError('请先作答')
    ref=disclosed(c,q)
    pics=[ref['image'],user] if ref.get('image') and str(user).startswith('data:image/png') else []
    if missing:res=dict(score=0 if q['status']=='已确认' and q['type'] in TYPES[:4] and not pics and not ref.get('image') else None,note='未作答')
    else:res=grade.grade(q,user,pics)
    return {**res,**ref}

def session(d):
    r=int(d['r'])
    with locks[r],db() as c:
        run=get(c,'runs',r)
        exam=bool(run['deadline'])
        op=d.get('op','read')
        n=int(d.get('n',run['pos']))
        def item():return allrows(c,'select * from items where r=? and n=?',r,n)[0]
        count=c.execute('select count(*) from items where r=?',(r,)).fetchone()[0]
        check(0<=n<count)
        i=item()
        rec=get(c,'questions',i['q'])
        q=load(rec['data'])
        expired=exam and now()>=run['deadline']
        if not run['done'] and not expired:
            if op in ('draft','submit') and not i['result']:
                c.execute('update items set draft=? where r=? and n=?',(dump(d['value']),r,n))
                c.commit()
                i=item()
            if op=='mark':c.execute('update items set marked=1-marked where r=? and n=?',(r,n))
            if op=='draft':return {}
            if op=='reveal' and not exam:c.execute('update items set shown=1 where r=? and n=?',(r,n))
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
        c.execute("update items set seen=1 where r=? and n=?",(r,n))
        c.execute("update runs set pos=? where id=?",(n,r))
        run=get(c,'runs',r)
        i=item()
        result=load(i['result']) if i['result'] else None
        data=public(q)
        if q.get('crop'):data['image']=crop_image(c,q['file'],q['page'],q['crop'])
        data.update(id=i['q'],fav=rec['fav'],focus=rec['focus'],options=extract.options(q['body']),blanks=grade.blanks(q['body']))
        nav=allrows(c,"""select n,seen,marked,result is not null as answered,
          exists(select 1 from json_each(draft) where value is not null and value!='') as filled
          from items where r=? order by n""",r)
        if exam and run['done']:
            for row in allrows(c,'select n,data,result from items join questions on q=id where r=? order by n',r):
                qq=load(row['data'])
                nav[row['n']].update(score=load(row['result'])['score'],type=qq['type'],topic=qq['topic'] or qq['chapter'] or qq['type'])
        return dict(run=run,q=data,nav=nav,value=load(i['draft']),result=result,ref=result or (disclosed(c,q) if i['shown'] and not exam else None),now=now())


@app.post('/api/<op>')
def api(op):
    d=request.get_json()
    if op=='connection':return engine.configure(d)
    if op=='suggest':
        with db() as c:
            q=load(get(c,'questions',d['id'])['data'])
        return engine.suggest(q)
    if op=='session':return session(d)
    with db(op not in ['state','page','report','history','detail']) as c:
        if op=='state':
            return dict(banks=allrows(c,'select * from banks order by id desc'),
                files=allrows(c,'select id,name,b,state,checked,(select count(*) from pages where f=files.id) as total from files order by id desc'),
                questions=listing(c),types=TYPES,
                runs=allrows(c,"""select runs.*,count(n) total,count(at) completed from runs join items on r=id group by id order by id desc"""),
                history=allrows(c,"select r,n,q,at,json_extract(result,'$.score') score from items where at is not null order by at desc,r desc,n"),
                connection=engine.public(),remote=bool(engine.current),vision=bool(engine.current.get('vision')))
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
                paths=[ROOT/f['path'] for f in allrows(c,'select path from files where b=?',b)]
                c.execute('delete from banks where id=?',(b,))
                c.commit()
                for file in paths:
                    file.unlink(missing_ok=True)
                    file.with_suffix('.pdf').unlink(missing_ok=True)
            return dict(b=b)
        if op=='page':
            pg=page(c,d['f'],d['p'])
            pg['visual']=(ROOT/get(c,'files',d['f'])['path']).suffix in ['.jpg','.png','.jpeg'] or (ROOT/get(c,'files',d['f'])['path']).with_suffix('.pdf').exists()
            return pg
        if op=='report':return load(get(c,'files',d['f'])['report'])
        if op=='detail':return load(get(c,'questions',d['id'])['data'])
        if op=='verify':return verify(c,d)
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
        if op=='check':
            f=get(c,'files',d['f'])
            check(f['state']=='待核对')
            rows=[load(q['data']) for q in allrows(c,'select data from questions where f=?',f['id'])]
            check(not any(q['review'] or q['status']=='答案待确认' for q in rows),'请先处理所有待确认题目')
            check(len(rows)==int(d['count']),f"已提取 {len(rows)} 题，差额 {int(d['count'])-len(rows)} 题，请从原文补录或排除非题目")
            c.execute("update files set checked=1,state='已核对' where id=?",(f['id'],))
            return {}
        if op=='flag':
            k=d['k']
            check(k in ('fav','wrong','master','focus'))
            c.execute('update questions set '+k+'=1-'+k+' where id=?',(d['id'],))
            return {}
        if op=='new':return newrun(c,d)
        if op=='retry':
            check(get(c,'files',d['f'])['state']=='解析失败')
            c.execute("update files set state='排队中' where id=?",(d['f'],))
            pool.submit(import_file,d['f'])
            return {}
    abort(404)

def timer():
    while True:
        time.sleep(3)
        with db() as c:ids=allrows(c,"select id from runs where done=0 and deadline>0 and deadline<=?",now())
        for r in ids:
            try:session(dict(r=r['id']))
            except Exception:traceback.print_exc()

if __name__=='__main__':
    from waitress import create_server
    threading.Thread(target=timer,daemon=True).start()
    http=create_server(app,host='127.0.0.1',port=int(os.getenv('PORT','8765')),threads=8,max_request_body_size=536870912)
    if os.getenv('STUDY_WINDOW')=='1':
        threading.Thread(target=http.run,daemon=True).start()
        sys.stdin.readline()
        http.task_dispatcher.shutdown(cancel_pending=False,timeout=15)
        http.close()
    else:http.run()

