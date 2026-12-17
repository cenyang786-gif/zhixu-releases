from pathlib import Path
import os,sqlite3,json,time,threading,uuid,traceback,hashlib
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import grade,documents,extract,word_import,engine,subjects,knowledge
from engine import TYPES
ROOT=Path(os.getenv('STUDY_DATA','data')).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
DB=ROOT/'study.sqlite3'
IMPORT_LIMIT=3
pool=ThreadPoolExecutor(max_workers=IMPORT_LIMIT,thread_name_prefix='import')
def dump(d):return json.dumps(d,ensure_ascii=False,separators=(',',':'))
def load(d):return json.loads(d)
def now():return int(time.time())
def allrows(c,sql,*p):return [dict(x) for x in c.execute(sql,p)]
def get(c,table,i):
    r=c.execute('select * from '+table+' where id=?',(i,)).fetchone()
    if not r:raise ValueError('记录不存在，请刷新')
    return dict(r)
def put(c,table,**d):
    return c.execute(f"insert into {table} ({','.join(d)}) values ({','.join('?' for _ in d)})",tuple(d.values())).lastrowid
@contextmanager
def db(write=False):
    c=sqlite3.connect(DB,timeout=45)
    c.row_factory=sqlite3.Row
    c.execute("pragma foreign_keys=ON")
    try:
        with c:
            if write:c.execute('begin immediate')
            yield c
    finally:c.close()
def init():
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists appearance(id integer primary key check(id=1),theme text not null,nav text not null);
        create table if not exists banks(id integer primary key autoincrement,name text,time int);
        create table if not exists files(id integer primary key autoincrement,b int references banks on delete cascade,name text,path text,state text,report text default '{}',checked int default 0);
        create table if not exists pages(f int references files on delete cascade,p int,txt text,mode text,primary key(f,p));
        create table if not exists questions(id integer primary key autoincrement,b int references banks on delete cascade,f int references files on delete cascade,data text,fav int default 0,focus int default 0,wrong int default 0,master int default 0,streak int default 0,due int default 0);
        create table if not exists runs(id integer primary key autoincrement,b int references banks on delete cascade,mode text,started int,deadline int,pos int default 0,done int default 0);
        create table if not exists items(r int references runs on delete cascade,n int,q int references questions on delete cascade,seen int default 0,marked int default 0,draft text default 'null',shown int default 0,result text,at int,primary key(r,n),unique(r,q));
        create index if not exists history on items(q,at);
        """)
        if 'subject' not in {r[1] for r in c.execute("pragma table_info(files)")} and c.execute('select 1 from files limit 1').fetchone():
            directory=ROOT/'backups'
            directory.mkdir(exist_ok=True)
            backup=sqlite3.connect(directory/f'before-subjects-{now()}.sqlite3')
            try:c.backup(backup)
            finally:backup.close()
        c.execute("begin immediate")
        migrate_subjects(c)
        # Older imports marked even explicitly answered unnumbered items for review.
        for row in allrows(c,"""select id,data from questions where json_extract(data,'$.status')='答案待确认'
                and json_extract(data,'$.num')='' and json_array_length(data,'$.candidates')=1"""):
            q=load(row['data'])
            if q.get('manual') or not extract.direct_answer(q):continue
            extract.resolve(q)
            if q['status']=='已确认':setq(c,row['id'],q)
        # Old results may still hold an empty snapshot from before confirmation.
        for row in allrows(c,'''select distinct q.id,q.data from items i join questions q on q.id=i.q
            where i.result is not null and json_extract(i.result,'$.score') is null
            and json_extract(i.result,'$.status') in ('答案待确认','暂无标准答案')
            and json_extract(q.data,'$.status')='已确认' '''):
            refresh_results(c,row['id'],load(row['data']))
        waiting=allrows(c,"select id from files where state not in ('待核对','已核对','解析失败')")
    for f in waiting:pool.submit(import_file,f['id'])

def subject_names(c,b):
    return [x[0] for x in c.execute("select distinct subject from files where b=? and subject!=''",(b,))]

def migrate_subjects(c):
    for table,fields in [('files',['subject','subject_reason','sha256']),('questions',['subject_override']),('runs',['subject'])]:
        known={r[1] for r in c.execute('pragma table_info('+table+')')}
        for field in fields:
            if field not in known:c.execute(f"alter table {table} add column {field} text not null default ''")
    for f in allrows(c,"select id,path from files where sha256=''"):
        p=ROOT/f['path']
        if p.is_file():
            c.execute('update files set sha256=? where id=?',(hashlib.sha256(p.read_bytes()).hexdigest(),f['id']))
    changed=set()
    for f in allrows(c,"select id,b,name from files where subject='' order by id"):
        text='\n'.join(x[0] for x in c.execute("select txt from pages where f=? order by p",(f['id'],)))
        name,reason=subjects.infer(f['name'],text)
        c.execute('update files set subject=?,subject_reason=? where id=?',(name,reason,f['id']))
        changed.add(f['b'])
    for b in changed:
        # Re-match only if there are separate answer sheets to disambiguate.
        if c.execute("select 1 from files where b=? and json_array_length(report,'$.keys')>0",(b,)).fetchone():
            match(c,b)
        c.execute("""update runs set subject=coalesce((select case when count(distinct f.subject)=1
          then min(f.subject) else '*' end from items i join questions q on q.id=i.q
          join files f on f.id=q.f where i.r=runs.id),'*') where b=? and subject=''""",(b,))

def recompute_question_stats(c,qid):
    rows=allrows(c,"select result,at from items where q=? and at is not null order by at,r,n",qid)
    wrong=streak=master=due=0
    for row in rows:
        sc=(load(row['result']) or {}).get('score')
        if sc is None:continue
        if sc<100:
            wrong,streak,master,due=1,0,0,row['at']
        else:
            streak+=1
            master=int(streak>=3)
            due=row['at']+86400*min(60,2**min(streak-1,6))
    c.execute('update questions set wrong=?,streak=?,master=?,due=? where id=?',(wrong,streak,master,due,qid))

def refresh_results(c,qid,q,corrected=False):
    """Refresh submitted answers only. Never submit a draft or call a cloud model."""
    src=q.get('source') or {}
    if src.get('crop') or src.get('image') or (q.get('generated') and not corrected):return
    objective=q['type'] in TYPES[:4]
    changed=False
    for item in allrows(c,'select r,n,draft,result from items where q=? and result is not null',qid):
        old=load(item['result'])
        pending=old.get('score') is None and old.get('status') in ('答案待确认','暂无标准答案')
        if not corrected and not pending:continue
        user=load(item['draft'])
        if objective and q['status']=='已确认':
            if q['type']==TYPES[3] and not isinstance(user,list) and user:continue
            if q['type']!=TYPES[3] and isinstance(user,list):continue
            res=grade.grade(q,user) if user and (not isinstance(user,list) or any(user)) else dict(score=0,note='未作答')
        elif q['status']!='已确认':
            res=dict(score=None,note=q['status'])
        else:
            res=dict(score=None,note='标准答案已更新，请对照原文自评或重新作答')
        res.update(answer=q['answer'],analysis=q.get('analysis',''),status=q['status'],source=src or None,
                   candidates_count=len(q.get('candidates',[])))
        c.execute('update items set result=? where r=? and n=?',(dump(res),item['r'],item['n']))
        changed=True
    if changed:recompute_question_stats(c,qid)

def setq(c,i,q):
    old=load(get(c,'questions',i)['data'])
    src=q.get('source') or {}
    prior=old.get('source') or {}
    # Keep the original lookup text across successive edits to a sourced answer.
    if (src.get('method')=='自定义修改' and has_memory_answer(old)
            and (src['file'],src['page'])==(prior['file'],prior['page'])):
        src['original_answer']=prior.get('original_answer',old.get('answer') or '')
    if old.get('body')==q.get('body') and old.get('type')==q.get('type') and any(old.get(k)!=q.get(k) for k in ('answer','status','analysis','source')):
        refresh_results(c,i,q,corrected=bool(q.get('manual') and old.get('answer')!=q.get('answer')))
    c.execute("update questions set data=? where id=?",(dump(q),i))
def match(c,b):
    fs=allrows(c,"select * from files where b=?",b)
    by_file={f['id']:f['subject'] for f in fs}
    qs=[(r['id'],load(r['data']),r['subject_override'] or by_file[r['f']]) for r in allrows(c,"select * from questions where b=?",b)]
    index={}
    original={}
    for i,q,subject in qs:
        q['candidates']=[a for a in q['candidates'] if a['method']!='题号匹配']
        index.setdefault((subject,q['num']),[]).append(q)
        original.setdefault((q['file'],q['num']),[]).append(q)
    for f in fs:
        report=load(f['report'])
        if 'keys' not in report:continue
        for a in report['keys']:
            # A key in the same document stays with its original item when the
            # user relabels that item. Other documents must share its subject.
            choices=(original.get((f['id'],a['num'])) or index.get((f['subject'],a['num']),[])) if a['num'] else []
            same=[q for q in choices if a['chapter'] and a['chapter']==q['chapter']]
            choices=same or choices
            if len(choices)>1:
                compatible=[q for q in choices if (q['type']==TYPES[2] and extract.truth_value(a['answer']) is not None)
                            or (q['type'] in TYPES[:2] and extract.selection_letters(a['answer']) and set(extract.selection_letters(a['answer']))<={k for k,_ in extract.options(q['body'])})]
                if len(compatible)==1 and all(q['type'] in TYPES[:3] for q in choices):choices=compatible
            a['count']=len(choices)
            for q in choices:
                q['candidates'].append(dict(a,uncertain=a['uncertain'] or len(choices)!=1 or a['file']!=q['file'] or bool(a['chapter'] and q['chapter'] and not same)))
        c.execute('update files set report=? where id=?',(dump(report),f['id']))
    for i,q,subject in qs:
        src=q.get('source')
        if src and src['file']!=q['file'] and by_file.get(src['file'])!=subject:
            q.update(manual=False,review=True,status='答案待确认',answer='',analysis='',source=None)
        if not q.get('manual'):
            extract.resolve(q)
        elif any(a['answer'] and a['answer']!=q['answer'] and a.get('file') not in q.get('audited',[]) for a in q['candidates']):
            q.update(manual=False,status="答案待确认",answer='',source=None,analysis='')
        if q['status']=='答案待确认':
            c.execute("update files set checked=0,state='待核对' where id=?",(q['file'],))
        setq(c,i,q)

def import_file(fid):
    def progress(s):
        with db() as c:c.execute("update files set state=? where id=?",(s,fid))
    try:
        with db() as c:f=get(c,'files',fid)
        progress('读取文件中')
        pages=[]
        for i,pair in enumerate(documents.pages(ROOT/f['path']),1):
            pages.append(pair)
            progress(f'读取第 {i} 页')
        if not pages:raise ValueError('文件中没有页面')
        auto=None
        if f['subject_reason']!='手动指定':
            progress('识别学科')
            with db() as c:known=subject_names(c,f['b'])
            auto=subjects.infer(f['name'],'\n'.join(s for s,_ in pages),known,cloud=True)
        progress('读取题号与原文标记')
        try:
            report=word_import.structured(ROOT/f['path'],pages,fid)
        except Exception:
            traceback.print_exc()
            report=None
        if report is None:
            report=extract.parse(pages,fid,lambda n,total:progress(f'云端识别 · 第 {n+1}–{min(n+80,total)} 行 / {total}'))
        qs=report.pop('questions')
        subj=auto[0] if auto else f['subject']
        # Never rewrite a numbered question that has a corresponding answer key.
        keyed={a['num'] for a in report.get('keys',[]) if a.get('num')}
        targets=[q for q in qs if q.get('num') not in keyed] if qs else qs
        gen_count,gen_issues=(0,[]) if keyed and not targets else knowledge.enrich_questions(targets,pages,fid,subject=subj,progress=progress)
        if gen_count:
            report['generated']=gen_count
            report['detected']=max(report.get('detected',0),len(qs))
        if gen_issues:
            report.setdefault('issues',[]).extend(gen_issues)
        with db(True) as c:
            b=get(c,'files',fid)['b']
            if auto:
                c.execute("update files set subject=?,subject_reason=? where id=? and subject_reason!='手动指定'",(*auto,fid))
            c.executemany('insert into pages values(?,?,?,?)',((fid,i,t,m) for i,(t,m) in enumerate(pages,1)))
            for q in qs:put(c,'questions',b=b,f=fid,data=dump(q))
            c.execute("update files set state='待核对',report=? where id=?",(dump(report),fid))
            match(c,b)
    except Exception as e:
        traceback.print_exc()
        with db() as c:c.execute("update files set state='解析失败', report=? where id=?",(dump(dict(error=str(e)[:260])),fid))

def mixed_runs(c,b):
    return [row[0] for row in c.execute('''select distinct i.r from items i
        join runs r on r.id=i.r join questions q on q.id=i.q
        where r.b is null and q.b=?''',(b,))]

def compact_runs(c,affected):
    for r_id in affected:
        rem=[x[0] for x in c.execute('select q from items where r=? order by n',(r_id,))]
        if not rem:
            c.execute('delete from runs where id=?',(r_id,))
        else:
            c.execute('update items set n=n+1000000 where r=?',(r_id,))
            for new_n,qid in enumerate(rem):
                c.execute('update items set n=? where r=? and q=?',(new_n,r_id,qid))
            c.execute('update runs set pos=min(pos,?) where id=?',(len(rem)-1,r_id))

def reparse_file(fid):
    def progress(s):
        with db() as c:c.execute("update files set state=? where id=?",(s,fid))
    try:
        with db() as c:
            f=get(c,'files',fid)
            pages=[(r['txt'],r['mode']) for r in allrows(c,'select txt,mode from pages where f=? order by p',fid)]
        if not pages:
            return import_file(fid)
        progress('重新解析题号与原文标记')
        try:
            report=word_import.structured(ROOT/f['path'],pages,fid)
        except Exception:
            traceback.print_exc()
            report=None
        if report is None:
            report=extract.parse(pages,fid,lambda n,total:progress(f'云端识别 · 第 {n+1}–{min(n+80,total)} 行 / {total}'))
        qs=report.pop('questions')
        # Never rewrite a numbered question that has a corresponding answer key.
        keyed={a['num'] for a in report.get('keys',[]) if a.get('num')}
        targets=[q for q in qs if q.get('num') not in keyed] if qs else qs
        gen_count,gen_issues=(0,[]) if keyed and not targets else knowledge.enrich_questions(targets,pages,fid,subject=f['subject'],progress=progress)
        if gen_count:
            report['generated']=gen_count
            report['detected']=max(report.get('detected',0),len(qs))
        if gen_issues:
            report.setdefault('issues',[]).extend(gen_issues)
        with db(True) as c:
            b=get(c,'files',fid)['b']
            existing=allrows(c,'select id,data from questions where f=? order by id',fid)
            affected=[r[0] for r in c.execute('select distinct i.r from items i join questions q on q.id=i.q where q.f=?',(fid,))]
            if len(existing)==len(qs) and affected:
                for row,q in zip(existing,qs):
                    old=load(row['data'])
                    if not old.get('manual'):setq(c,row['id'],q)
            else:
                answered={r[0] for r in c.execute('select distinct i.q from items i join questions q on q.id=i.q where q.f=? and i.at is not null',(fid,))}
                for row in existing:
                    if row['id'] not in answered:
                        c.execute('delete from questions where id=?',(row['id'],))
                kept_bodies={load(r['data']).get('body') for r in existing if r['id'] in answered}
                for q in qs:
                    if q.get('body') not in kept_bodies:
                        put(c,'questions',b=b,f=fid,data=dump(q))
                if affected:compact_runs(c,affected)
            c.execute("update files set state='待核对',checked=0,report=? where id=?",(dump(report),fid))
            match(c,b)
    except Exception as e:
        traceback.print_exc()
        with db() as c:c.execute("update files set state='解析失败', report=? where id=?",(dump(dict(error=str(e)[:260])),fid))

def public(q):
    return {k:q.get(k) for k in ('num','file','page','body','type','chapter','topic','status','review','crop','generated','knowledge_source')}
def has_memory_answer(q):
    src=q.get('source') or {}
    if (q.get('status')!='已确认' or q.get('review') or q.get('generated') or src.get('uncertain')
            or not src.get('file') or not src.get('page') or src.get('method') in ('知识点出题','AI 建议位置')):
        return False
    edited=src.get('method')=='自定义修改' and 'original_answer' in src
    if not edited and (src.get('method')=='自定义修改' or src.get('image')):return False
    return bool((q.get('answer') or '').strip() or src.get('crop') or src.get('image'))

def listing(c,b=0):
    sql="""select q.*,coalesce(nullif(q.subject_override,''),f.subject) subject,count(i.at) attempts, sum(case when json_extract(i.result,'$.score')=100 then 1 else 0 end) correct,
    sum(case when json_extract(i.result,'$.score')<100 then 1 else 0 end) errors,max(i.at) last
    from questions q join files f on f.id=q.f left join items i on i.q=q.id """
    # File IDs follow selection order; question IDs now reflect worker completion.
    out=allrows(c,sql+('where q.b=? ' if b else '')+'group by q.id order by q.f,q.id',*([b] if b else []))
    for r in out:
        data=load(r.pop('data'))
        r.update(public(data),has_original=has_memory_answer(data))
        r['level']='重点复习' if r['focus'] else '已掌握' if r['master'] else '不熟悉' if r['attempts'] else '未做'
    return out

