from pathlib import Path
import os,sqlite3,json,time,threading,uuid,traceback
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import documents,extract,word_import,engine
from engine import TYPES
ROOT=Path(os.getenv('STUDY_DATA','data')).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
DB=ROOT/'study.sqlite3'
pool=ThreadPoolExecutor(1)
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
        create table if not exists banks(id integer primary key autoincrement,name text,time int);
        create table if not exists files(id integer primary key autoincrement,b int references banks on delete cascade,name text,path text,state text,report text default '{}',checked int default 0);
        create table if not exists pages(f int references files on delete cascade,p int,txt text,mode text,primary key(f,p));
        create table if not exists questions(id integer primary key autoincrement,b int references banks on delete cascade,f int references files on delete cascade,data text,fav int default 0,focus int default 0,wrong int default 0,master int default 0,streak int default 0,due int default 0);
        create table if not exists runs(id integer primary key autoincrement,b int references banks on delete cascade,mode text,started int,deadline int,pos int default 0,done int default 0);
        create table if not exists items(r int references runs on delete cascade,n int,q int references questions on delete cascade,seen int default 0,marked int default 0,draft text default 'null',shown int default 0,result text,at int,primary key(r,n),unique(r,q));
        create index if not exists history on items(q,at);
        """)
        for f in allrows(c,"select id from files where state not in ('待核对','已核对','解析失败')"):
            pool.submit(import_file,f['id'])

def setq(c,i,q):
    c.execute("update questions set data=? where id=?",(dump(q),i))
def match(c,b):
    qs=[(r['id'],load(r['data'])) for r in allrows(c,"select * from questions where b=?",b)]
    index={}
    for i,q in qs:
        q['candidates']=[a for a in q['candidates'] if a['method']!='题号匹配']
        index.setdefault(q['num'],[]).append(q)
    for f in allrows(c,"select * from files where b=?",b):
        report=load(f['report'])
        if 'keys' not in report:continue
        for a in report['keys']:
            choices=index.get(a['num'],[]) if a['num'] else []
            same=[q for q in choices if a['chapter'] and a['chapter']==q['chapter']]
            choices=same or choices
            a['count']=len(choices)
            for q in choices:
                q['candidates'].append(dict(a,uncertain=a['uncertain'] or len(choices)!=1 or a['file']!=q['file'] or bool(a['chapter'] and q['chapter'] and not same)))
        c.execute('update files set report=? where id=?',(dump(report),f['id']))
    for i,q in qs:
        if not q.get('manual'):
            if q['type']==TYPES[0] and any(len(a['answer'])>1 and extract.re.fullmatch('[A-H、,， ]+',a['answer']) for a in q['candidates']):q['type']=TYPES[1]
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
        progress('读取题号与原文标记')
        try:
            report=word_import.structured(ROOT/f['path'],pages,fid)
        except Exception:
            traceback.print_exc()
            report=None
        if report is None:
            report=extract.parse(pages,fid,lambda n,total:progress(f'云端识别 · 第 {n+1}–{min(n+80,total)} 行 / {total}'))
        qs=report.pop('questions')
        with db(True) as c:
            b=get(c,'files',fid)['b']
            c.executemany('insert into pages values(?,?,?,?)',((fid,i,t,m) for i,(t,m) in enumerate(pages,1)))
            for q in qs:put(c,'questions',b=b,f=fid,data=dump(q))
            c.execute("update files set state='待核对',report=? where id=?",(dump(report),fid))
            match(c,b)
    except Exception as e:
        traceback.print_exc()
        with db() as c:c.execute("update files set state='解析失败', report=? where id=?",(dump(dict(error=str(e)[:260])),fid))
def public(q):
    return {k:q.get(k) for k in ('num','file','page','body','type','chapter','topic','status','review','crop')}
def listing(c,b=0):
    sql="""select q.*,count(i.at) attempts, sum(case when json_extract(i.result,'$.score')=100 then 1 else 0 end) correct,
    sum(case when json_extract(i.result,'$.score')<100 then 1 else 0 end) errors,max(i.at) last
    from questions q left join items i on i.q=q.id """
    out=allrows(c,sql+('where q.b=? ' if b else '')+'group by q.id order by q.id',*([b] if b else []))
    for r in out:
        r.update(public(load(r.pop('data'))))
        r['level']='重点复习' if r['focus'] else '已掌握' if r['master'] else '不熟悉' if r['attempts'] else '未做'
    return out

