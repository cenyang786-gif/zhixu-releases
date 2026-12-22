from pathlib import Path
import os,sqlite3,json,time,threading,uuid,hashlib,re
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import grade,documents,extract,word_import,engine,subjects,knowledge
import updates
# Legacy launchers load the updater before replacing files on disk. Pick up
# the just-verified support module on the first start after such an upgrade.
if not hasattr(updates,'download_progress'):
    import importlib
    importlib.reload(updates)
diagnostics=updates.diagnostics
import logging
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
def backup_database():
    # Before the first migration on a new version, including wizard installs.
    if not DB.is_file() or not DB.stat().st_size:return
    version=updates.config()['version']
    updates.version(version)
    dest=ROOT/'backups'/('before-'+version+'.sqlite3')
    if dest.exists():return
    dest.parent.mkdir(exist_ok=True)
    temp=dest.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    try:
        with db() as src:
            target=sqlite3.connect(temp)
            try:
                src.backup(target)
                if target.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('数据库备份校验失败')
            finally:target.close()
        temp.replace(dest)
    finally:temp.unlink(missing_ok=True)

def init():
    backup_database()
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists appearance(id integer primary key check(id=1),theme text not null,nav text not null);
        create table if not exists practice_layout(id integer primary key check(id=1),layout text not null);
        create table if not exists practice_shortcuts(id integer primary key check(id=1),bindings text not null);
        create table if not exists banks(id integer primary key autoincrement,name text,time int);
        create table if not exists recycle(id integer primary key autoincrement,b int not null,kind text not null,
            title text not null,name text not null,created int not null,amount int not null,data text not null);
        create table if not exists files(id integer primary key autoincrement,b int references banks on delete cascade,name text,path text,state text,report text default '{}',checked int default 0);
        create table if not exists pages(f int references files on delete cascade,p int,txt text,mode text,primary key(f,p));
        create table if not exists questions(id integer primary key autoincrement,b int references banks on delete cascade,f int references files on delete cascade,data text,fav int default 0,focus int default 0,wrong int default 0,master int default 0,streak int default 0,due int default 0);
        create table if not exists last_edit(q integer primary key references questions on delete cascade,data text);
        create table if not exists ai_explanations(q integer primary key references questions on delete cascade,
            signature text not null,data text not null);
        create table if not exists merged(q integer primary key references questions on delete cascade,kept integer references questions on delete cascade);
        create table if not exists runs(id integer primary key autoincrement,b int references banks on delete cascade,mode text,started int,deadline int,pos int default 0,done int default 0);
        create table if not exists items(r int references runs on delete cascade,n int,q int references questions on delete cascade,seen int default 0,marked int default 0,draft text default 'null',shown int default 0,result text,at int,primary key(r,n),unique(r,q));
        create index if not exists history on items(q,at);
        create table if not exists prior_attempts(
            id integer primary key,r int not null,q int not null,draft text,result text not null,at int not null,
            foreign key(r,q) references items(r,q) on delete cascade);
        create index if not exists prior_history on prior_attempts(q,at);
        create view if not exists attempt_history as
            select r,n,q,at,json_extract(result,'$.score') score,
                   coalesce(json_extract(result,'$.note'),'')='未作答' skipped,0 prior
              from items where at is not null
            union all
            select a.r,i.n,a.q,a.at,json_extract(a.result,'$.score'),
                   coalesce(json_extract(a.result,'$.note'),'')='未作答',a.id
              from prior_attempts a join items i on i.r=a.r and i.q=a.q;
        """)
        c.execute("begin immediate")
        # Keep the source file, its pages and its report together even when a
        # template contains several subjects. Subject cards use listing()'s
        # effective per-question subject, never a user-entered bank name.
        if 'subject_library' not in {row[1] for row in c.execute('pragma table_info(banks)')}:
            c.execute('alter table banks add column subject_library integer not null default 0')
        c.execute('create unique index if not exists one_subject_library on banks(subject_library) where subject_library=1')
        migrate_subjects(c)
        if 'shuffle_options' not in {row[1] for row in c.execute('pragma table_info(runs)')}:
            c.execute('alter table runs add column shuffle_options integer not null default 0')
        if 'memory_view' not in {row[1] for row in c.execute('pragma table_info(runs)')}:
            c.execute('alter table runs add column memory_view text')
        if 'practice_setup' not in {row[1] for row in c.execute('pragma table_info(runs)')}:
            c.execute('alter table runs add column practice_setup text')
        if 'option_order' not in {row[1] for row in c.execute('pragma table_info(items)')}:
            c.execute('alter table items add column option_order text')
        # Only repair deterministic footer suffixes. Leave manual answers untouched.
        for row in allrows(c,"select id,data from questions where json_extract(data,'$.type') in (?,?)",*TYPES[:2]):
            q=load(row['data'])
            if q.get('manual') or q.get('generated') or len(q.get('candidates',[]))!=1:continue
            a=q['candidates'][0]
            v=a.get('answer','')
            if a.get('uncertain') or v==extract.clean_choice_answer(v,a.get('page',1)):continue
            extract.resolve(q)
            if q['status']=='已确认' and grade.grade(q,'D')['score'] is not None:
                setq(c,row['id'],q)
                refresh_results(c,row['id'],q,corrected=True)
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

def subject_library(c):
    row=c.execute('select id from banks where subject_library=1').fetchone()
    return row[0] if row else None

def subject_names(c,b):
    return [x[0] for x in c.execute("""select subject from files where b=? and subject!=''
        union select subject_override from questions where b=? and subject_override!=''""",(b,b))]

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

def is_frequent(mistakes,master):
    return mistakes>=2 and not master

def recompute_question_stats(c,qid):
    rows=allrows(c,"select score,at from attempt_history where q=? order by at,r,prior=0,prior",qid)
    wrong=streak=master=due=0
    for row in rows:
        sc=row['score']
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
    for item in allrows(c,'''select r,n,draft,result,0 prior from items where q=? and result is not null
            union all select r,null,draft,result,id from prior_attempts where q=?''',qid,qid):
        old=load(item['result'])
        if old.get('cause') in ('识别有误','标准答案有误'):continue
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
        if item['prior']:
            c.execute('update prior_attempts set result=? where id=?',(dump(res),item['prior']))
        else:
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
    if old.get('body')==q.get('body') and (old.get('type')==q.get('type') or (old.get('type') in TYPES[:2] and q.get('type') in TYPES[:2])):
        changed=any(old.get(k)!=q.get(k) for k in ('answer','edited_options','type'))
        if changed or any(old.get(k)!=q.get(k) for k in ('status','analysis','source')):
            refresh_results(c,i,q,corrected=bool(q.get('manual') and changed))
    c.execute("update questions set data=? where id=?",(dump(q),i))
def match(c,b):
    fs=allrows(c,"select * from files where b=?",b)
    by_file={f['id']:f['subject'] for f in fs}
    qs=[(r['id'],load(r['data']),r['subject_override'] or by_file[r['f']]) for r in allrows(c,"select * from questions where b=?",b)]
    index={}
    original={}
    for i,q,subject in qs:
        q['candidates']=[a for a in q['candidates'] if a['method']!='题号匹配']
        if q.get('template') or q.get('package'):continue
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
            if len(choices)>1 and a.get('chapter') and not same:
                # A chapter explicitly identified in the key cannot be silently
                # mapped to another chapter with the same question number.
                choices=[q for q in choices if not q['chapter']]
            else:choices=same or choices
            if len(choices)>1 and a.get('declared'):
                exact=[q for q in choices if q['type']==a['declared']]
                if exact:choices=exact
            if len(choices)>1:
                compatible=[q for q in choices if (q['type']==TYPES[2] and extract.truth_value(a['answer']) is not None)
                            or (q['type'] in TYPES[:2] and extract.selection_letters(a['answer']) and set(extract.selection_letters(a['answer']))<={k for k,_ in extract.options(q['body'])})]
                if len(compatible)==1 and all(q['type'] in TYPES[:3] for q in choices):choices=compatible
            a['count']=len(choices)
            for q in choices:
                q['candidates'].append(dict(a,uncertain=a['uncertain'] or len(choices)!=1 or a['file']!=q['file'] or bool(a['chapter'] and q['chapter'] and not same)))
        c.execute('update files set report=? where id=?',(dump(report),f['id']))
    for i,q,subject in qs:
        if q.get('template') or q.get('package'):continue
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

def read_template(path,fid):
    """Validate the complete file before any questions are committed."""
    rows=documents.template_rows(path)
    if rows is None:return None
    return validate_template(rows,fid)

def validate_template(rows,fid):
    options=documents.OPTION_FIELDS
    def signature(row):
        return tuple(row.get(k,'').strip() for k in documents.TEMPLATE_FIELDS)
    samples={signature(x) for x in documents.template_examples()}
    pages,questions,errors=[],[],[]
    skipped=0
    for location,raw in rows:
        row={k:v.replace('\r\n','\n').strip() for k,v in raw.items()}
        if not any(row.values()):continue
        if signature(row) in samples:
            skipped+=1
            continue
        try:
            missing=[k for k in ['学科','题型','题干','标准答案'] if not row.get(k)]
            if missing:raise ValueError('请填写'+'、'.join(missing))
            subject=subjects.clean(row['学科'])
            ty=row['题型']
            if ty not in TYPES:
                ty={'单选':'单项选择题','单选题':'单项选择题','多选':'多项选择题','多选题':'多项选择题',
                    '判断':'判断题','填空':'填空题','简答':'简答题','绘图题':'画图题','名词解释':'名词解释题'}.get(ty)
            if ty not in TYPES:raise ValueError('题型不在模板的 12 种题型中')
            stem=row['题干']
            answer=row['标准答案']
            opts=[row.get(k,'') for k in options]
            while opts and not opts[-1]:opts.pop()
            if ty in TYPES[:2]:
                if len(opts)<2 or not all(opts):raise ValueError('选项必须从 A 开始连续填写，至少两项')
                if len(set(opts))!=len(opts):raise ValueError('有重复的选项内容')
                key=extract.selection_letters(answer)
                if not key or not set(key)<=set('ABCDEFGH'[:len(opts)]):
                    raise ValueError('标准答案应为已填写的选项字母')
                if (ty==TYPES[0])!=(len(key)==1):raise ValueError('单选只填一个字母，多选至少填写两个不同字母')
                answer=key
            elif opts:raise ValueError('非选择题请清空选项列')
            elif ty==TYPES[2]:
                truth=extract.truth_value(answer)
                if truth is None:raise ValueError('判断题答案请填正确或错误')
                answer='正确' if truth else '错误'
            elif ty==TYPES[3]:
                if not re.search(r'_{2,}|＿{2,}|[（(]\s*[)）]',stem):raise ValueError('填空题请用 ____ 标出空格')
                if grade.blanks(stem)!=len(re.split('[；;]',answer)) or not all(s.strip() for s in re.split('[；;]',answer)):
                    raise ValueError('填空数量和答案数量不一致，请按顺序用中文分号分隔')
        except ValueError as exc:
            errors.append(location+'，'+str(exc))
            continue
        n=len(questions)+1
        pages.append((documents.template_text(row),'知序模板 · '+location))
        src=dict(file=fid,page=n,method='模板标准答案',answer=answer,original_answer=row['标准答案'],
                 analysis=row.get('解析',''),uncertain=False)
        q=dict(file=fid,page=n,num=str(n),body=stem,type=ty,declared=ty,chapter=row.get('章节',''),
               topic=row.get('知识点',''),analysis=src['analysis'],answer=answer,source=src,candidates=[src],
               review=False,status='已确认',template=True,template_subject=subject)
        if opts:
            q.update(edited_options=opts,edited_stem=stem,choice_hint=ty)
            q['body']=extract.display_body(q)
        questions.append(q)
    if errors:
        raise documents.TemplateError(f'模板有 {len(errors)} 处需修改。'+'。'.join(errors[:4]))
    if not questions:raise documents.TemplateError('没有可导入的新题。请替换模板示例或新增题目后再上传。')
    return pages,dict(questions=questions,detected=len(questions),numbered=len(questions),ai=0,failed=0,
                      issues=[],keys=[],template=True,skipped_examples=skipped)

def insert_question(c,b,f,q):
    override=q.get('template_subject','')
    if override==f['subject'] or f['subject_reason']=='手动指定':override=''
    put(c,'questions',b=b,f=f['id'],data=dump(q),subject_override=override)

def verify_template(c,f,qs,report):
    stored=allrows(c,'select data,subject_override from questions where f=? order by id',f['id'])
    if len(stored)!=len(qs):
        raise documents.TemplateError('模板题数与保存结果不一致，已取消本次导入')
    for index,(expected,row) in enumerate(zip(qs,stored),1):
        subject=f['subject'] if f['subject_reason']=='手动指定' else expected['template_subject']
        if load(row['data'])!=expected or (row['subject_override'] or f['subject'])!=subject:
            raise documents.TemplateError(f'第 {index} 题保存结果不一致，已取消本次导入')
    report['verified']=len(stored)

def parse_material(f,pages,progress,subj):
    fid=f['id']
    try:
        report=word_import.structured(ROOT/f['path'],pages,fid)
    except Exception as exc:
        if diagnostics.permission_error(exc):raise
        diagnostics.record(logging.WARNING, f'using fallback parser file={fid}', exc)
        report=None
    if report is None:
        report=extract.parse(pages,fid,lambda n,total:progress(f'云端识别 · 第 {n+1}–{min(n+80,total)} 行 / {total}'))
    qs=report.pop('questions')
    # Never rewrite a numbered question that has a corresponding answer key.
    keyed={a['num'] for a in report.get('keys',[]) if a.get('num')}
    targets=[q for q in qs if q.get('num') not in keyed] if qs else qs
    gen_count,gen_issues=(0,[]) if keyed and not targets else knowledge.enrich_questions(targets,pages,fid,subject=subj,progress=progress)
    if gen_count:
        report['generated']=gen_count
        report['detected']=max(report.get('detected',0),len(qs))
    if gen_issues:
        report.setdefault('issues',[]).extend(gen_issues)
    return qs,report

def import_file(fid):
    def progress(s):
        with db() as c:c.execute("update files set state=? where id=?",(s,fid))
    diagnostics.record(logging.INFO, f'import started file={fid}')
    try:
        with db() as c:f=get(c,'files',fid)
        progress('读取文件中')
        template=read_template(ROOT/f['path'],fid)
        if template:
            pages,report=template
            qs=report.pop('questions')
            auto=(qs[0]['template_subject'],'模板学科') if f['subject_reason']!='手动指定' else None
        else:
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
            qs,report=parse_material(f,pages,progress,auto[0] if auto else f['subject'])
        with db(True) as c:
            b=get(c,'files',fid)['b']
            if auto:
                c.execute("update files set subject=?,subject_reason=? where id=? and subject_reason!='手动指定'",(*auto,fid))
            c.executemany('insert into pages values(?,?,?,?)',((fid,i,t,m) for i,(t,m) in enumerate(pages,1)))
            f=get(c,'files',fid)
            for q in qs:insert_question(c,b,f,q)
            if template:verify_template(c,f,qs,report)
            c.execute("update files set state='待核对',report=? where id=?",(dump(report),fid))
            if not template:match(c,b)
        diagnostics.record(logging.INFO, f'import completed file={fid}')
    except Exception as e:
        import_failed(fid,e)

def import_failed(fid,exc):
    diagnostics.background_failure(f'import failed file={fid}',exc)
    text='资料解析失败。请重试，若仍失败请将 log 文件发送给开发者。'
    if isinstance(exc,documents.TemplateError):text=str(exc)
    if diagnostics.permission_error(exc):text=diagnostics.ADMIN
    try:
        with db() as c:c.execute("update files set state='解析失败', report=? where id=?",(dump(dict(error=text,log_path=diagnostics.log_path())),fid))
    except (OSError,sqlite3.Error) as error:
        diagnostics.background_failure(f'could not update import status file={fid}',error)

def mixed_runs(c,b):
    return [row[0] for row in c.execute('''select distinct i.r from items i
        join runs r on r.id=i.r join questions q on q.id=i.q
        where r.b is null and q.b=?''',(b,))]

def compact_runs(c,affected):
    for r_id in affected:
        rem=list(c.execute('select n,q from items where r=? order by n',(r_id,)))
        if not rem:
            c.execute('delete from runs where id=?',(r_id,))
        else:
            # Preserve the selected question when earlier items were removed.
            # If the selected one is gone, continue with the next surviving item.
            pos=get(c,'runs',r_id)['pos']
            new_pos=min(sum(n<pos for n,_ in rem),len(rem)-1)
            c.execute('update items set n=n+1000000 where r=?',(r_id,))
            for new_n,(_,qid) in enumerate(rem):
                c.execute('update items set n=? where r=? and q=?',(new_n,r_id,qid))
            c.execute('update runs set pos=? where id=?',(new_pos,r_id))

def deletion_key(q):
    # The original file stays available for source references. Keep only a digest
    # of the source identity so re-parsing does not resurrect matching questions.
    content='template' if q.get('template') else q.get('knowledge_source') or q.get('body','')
    key=[q.get('page'),q.get('num'),content]
    return hashlib.sha256(dump(key).encode()).hexdigest()

def omit_deleted(qs,old_report,report):
    removed=old_report.get('deleted_keys',{})
    if not removed:return qs
    report['deleted_keys']=removed
    remaining=removed.copy()
    kept=[]
    for q in qs:
        key=deletion_key(q)
        if remaining.get(key,0):remaining[key]-=1
        else:kept.append(q)
    report['deleted_count']=len(qs)-len(kept)
    return kept

def reparse_file(fid):
    def progress(s):
        with db() as c:c.execute("update files set state=? where id=?",(s,fid))
    diagnostics.record(logging.INFO, f'reparse started file={fid}')
    try:
        with db() as c:
            f=get(c,'files',fid)
            pages=[(r['txt'],r['mode']) for r in allrows(c,'select txt,mode from pages where f=? order by p',fid)]
        if not pages:
            return import_file(fid)
        progress('重新解析题号与原文标记')
        template=read_template(ROOT/f['path'],fid)
        if load(f['report']).get('template') and not template:
            raise documents.TemplateError('模板结构已变化，请核对原文件后重新导入')
        if template:
            pages,report=template
            qs=report.pop('questions')
            report['verified']=load(f['report']).get('verified',0)
        else:
            qs,report=parse_material(f,pages,progress,f['subject'])
        qs=omit_deleted(qs,load(f['report']),report)
        with db(True) as c:
            b=get(c,'files',fid)['b']
            existing=allrows(c,'select id,data from questions where f=? order by id',fid)
            affected=[r[0] for r in c.execute('select distinct i.r from items i join questions q on q.id=i.q where q.f=?',(fid,))]
            protected={r['id'] for r in existing if load(r['data']).get('manual')}
            if len(existing)==len(qs) and (affected or protected):
                for row,q in zip(existing,qs):
                    old=load(row['data'])
                    if not old.get('manual'):setq(c,row['id'],q)
            else:
                answered={r[0] for r in c.execute('select distinct i.q from items i join questions q on q.id=i.q where q.f=? and i.at is not null',(fid,))}
                answered.update(protected)
                for row in existing:
                    if row['id'] not in answered:
                        c.execute('delete from questions where id=?',(row['id'],))
                kept_bodies={load(r['data']).get('body') for r in existing if r['id'] in answered}
                for q in qs:
                    if q.get('body') not in kept_bodies:
                        insert_question(c,b,f,q)
                if affected:compact_runs(c,affected)
            c.execute("update files set state='待核对',checked=0,report=? where id=?",(dump(report),fid))
            if not template:match(c,b)
        diagnostics.record(logging.INFO, f'reparse completed file={fid}')
    except Exception as e:
        import_failed(fid,e)

def public(q):
    return dict({k:q.get(k) for k in ('num','file','page','body','type','chapter','topic','status','review','crop','generated','knowledge_source')},body=extract.display_body(q))
def has_memory_answer(q):
    src=q.get('source') or {}
    if (q.get('status')!='已确认' or q.get('review') or q.get('generated') or src.get('uncertain')
            or not src.get('file') or not src.get('page') or src.get('method') in ('知识点出题','AI 建议位置')):
        return False
    if src.get('method')=='题库包':return bool(q.get('answer') or src.get('crop') or src.get('image'))
    edited=src.get('method')=='自定义修改' and 'original_answer' in src
    if not edited and (src.get('method')=='自定义修改' or src.get('image')):return False
    return bool((q.get('answer') or '').strip() or src.get('crop') or src.get('image'))

def listing(c,b=0):
    sql="""select q.*,coalesce(nullif(q.subject_override,''),f.subject) subject,count(i.at) attempts,
    count(case when i.score=100 then 1 end) correct,count(case when i.score<100 then 1 end) errors,
    count(case when i.score<100 and not i.skipped then 1 end) mistakes,max(i.at) last
    from questions q join files f on f.id=q.f left join attempt_history i on i.q=q.id """
    # File IDs follow selection order; question IDs now reflect worker completion.
    out=allrows(c,sql+'where q.id not in (select q from merged) '+('and q.b=? ' if b else '')+'group by q.id order by q.f,q.id',*([b] if b else []))
    for r in out:
        data=load(r.pop('data'))
        r.update(public(data),has_original=has_memory_answer(data))
        r['frequent']=is_frequent(r['mistakes'],r['master'])
        r['level']='重点复习' if r['focus'] or r['frequent'] else '已掌握' if r['master'] else '不熟悉' if r['attempts'] else '未做'
    return out


def health(q):
    reasons=[]
    if q.get('declared') and q['declared']!=q['type'] and not q.get('manual'):reasons.append('原文题型不一致')
    if q['type'] in TYPES[:2]:
        opts=extract.question_options(q)
        _,values=extract.option_fields(q)
        if 'edited_options' not in q and not extract.option_sequence_valid(q['body']):reasons.append('选项缺失、重复编号或顺序异常')
        elif len({grade.normalize(v) for v in values})!=len(values):reasons.append('选项内容重复')
        answers=[q['answer']] if q.get('answer') else [a.get('answer','') for a in q.get('candidates',[])]
        for v in answers:
            if not v:continue
            key=grade.choice_key(v,opts)
            if not key:
                if v.strip() in ('0','Ｏ','O','〇','8','6','1','I'):reasons.append('字母与数字易混，请对照原图')
                else:reasons.append('答案含页码或非选项文字')
            elif not set(key)<={k for k,_ in opts}:reasons.append('答案超出选项范围')
            elif q['type']==TYPES[0] and len(key)!=1:reasons.append('单选题有多个答案')
            elif q['type']==TYPES[1] and len(key)<2 and not q.get('variable_choice') and '不定项' not in q['body']:reasons.append('多选题仅一个答案')
    if q.get('ocr') and q.get('review'):reasons.append('扫描件需核对')
    if q.get('status')!='已确认':reasons.append(q.get('status') or '待核对')
    elif q['type'] in TYPES[2:4] and not (q.get('source') or {}).get('image'):
        result=grade.grade(q,[])
        if result['score'] is None:reasons.append(result['note'])
    if q.get('review') and not reasons:reasons.append('题目待核对')
    return list(dict.fromkeys(reasons))

def protected_questions(c,fid):
    # Untouched slots in an old practice list have no student response to remap.
    return {r[0] for r in c.execute('''select distinct i.q from items i join questions q on i.q=q.id
        join runs r on i.r=r.id where q.f=? and (i.seen or i.result is not null or i.shown or i.marked
        or i.draft not in ('null','""','[]') or (r.deadline>0 and not r.done))''',(fid,))}

def inspect_questions(c,f):
    # Match by source coordinates, never by position in a possibly changed list.
    from collections import defaultdict
    fid=f['id']
    pages=[(r['txt'],r['mode']) for r in allrows(c,'select txt,mode from pages where f=? order by p',fid)]
    path=ROOT/(f.get('path') or '')
    report={'questions':[]} if load(f['report']).get('template') else None
    if report is None and path.suffix=='.docx' and path.is_file():
        try:report=word_import.structured(path,pages,fid)
        except Exception as exc:diagnostics.record(logging.WARNING,'inspection using fallback parser',exc)
    if not report:report=extract.parse(pages,fid,use_ai=False)
    lookup=defaultdict(list)
    def key(q):return q['page'],q.get('chapter',''),q.get('num','')
    for q in report['questions']:lookup[key(q)].append(q)
    active=protected_questions(c,fid)
    issues=[]
    targets={}
    for row in allrows(c,'select id,data from questions where f=?',fid):
        old=load(row['data'])
        reasons=health(old)
        choices=lookup[key(old)]
        if len(choices)>1 or not old.get('num'):
            bodies={old['body']}
            if old['type']==TYPES[3] and old.get('answer') and old['body'].count('____')==1:
                bodies.add(old['body'].replace('____',old['answer']))
            choices=[q for q in choices if q['body'] in bodies or (old.get('knowledge_source') and knowledge.strip_num(q['body'])==old['knowledge_source'])]
        new=choices[0] if len(choices)==1 else None
        if new and not old.get('manual'):
            if new.get('declared') and new['type']!=old['type']:reasons.append('原文标为'+new['type'])
            if new['type'] in TYPES[:2] and not old.get('generated') and new['body']!=old['body'] and extract.options(new['body']):
                reasons.append('选项与重新提取的原文不同')
        if not reasons:continue
        if new and new.get('ocr') and not engine.current.get('vision'):
            reasons.append('需要支持图片的云端模型或手动核对')
            new=None
        if new and row['id'] in active and (new['type']!=old['type'] or new['body']!=old['body'] or knowledge.is_knowledge_statement(new)):
            reasons.append('已有作答或浏览记录，请手动核对')
            new=None
        if new and not old.get('manual'):
            if not new['candidates']:
                new['candidates']=[a for a in old.get('candidates',[]) if a.get('method')=='题号匹配']
            targets[row['id']]=(row['data'],new)
        issues.append(dict(id=row['id'],reasons=list(dict.fromkeys(reasons)),retry=row['id'] in targets))
    return issues,targets

def repair_questions(fid):
    with db() as c:
        f=get(c,'files',fid)
        issues,targets=inspect_questions(c,f)
    if engine.current.get('vision'):
        # A second transcription is used only where both complete readings agree.
        # Conflicting letters and incomplete option groups still need a human.
        scans={}
        for _,q in targets.values():
            if not q.get('ocr') or not q['num'] or q['type'] not in TYPES[:3] or len(q['candidates'])!=1:continue
            p=q['page']
            if p not in scans:
                try:
                    reading=engine.ocr(documents.preview(ROOT/f['path'],p))
                    scans[p]=extract.parse([(reading,'OCR')],fid,use_ai=False)['questions']
                except Exception:scans[p]=[]
            readings=[x for x in scans[p] if x['num']==q['num'] and x['type']==q['type']]
            if len(readings)!=1 or len(readings[0]['candidates'])!=1:continue
            other=readings[0]
            a=q['candidates'][0]
            if a['method'] not in ('同题标注','题干括号内标记') or a['page']!=p:continue
            if word_import.norm(q['body'])!=word_import.norm(other['body']):continue
            if word_import.norm(a['answer'])!=word_import.norm(other['candidates'][0]['answer']):continue
            if q['type'] in TYPES[:2] and not extract.selection_letters(a['answer']):continue
            if q['type']==TYPES[2] and extract.truth_value(a['answer']) is None:continue
            q['review']=a['uncertain']=False
            a['method']='原页两次转录一致'
    points=[q for _,q in targets.values() if knowledge.is_knowledge_statement(q)]
    if points:knowledge.enrich_questions(points,[],fid,subject=f['subject'])
    fixed=0
    with db(True) as c:
        active=protected_questions(c,fid)
        for i,(snapshot,q) in targets.items():
            row=c.execute('select data from questions where id=?',(i,)).fetchone()
            if not row or row[0]!=snapshot:continue
            extract.resolve(q)
            if health(q):continue
            old=load(snapshot)
            if (q['type']!=old['type'] or q['body']!=old['body']) and i in active:continue
            c.execute('insert or replace into last_edit values(?,?)',(i,snapshot))
            setq(c,i,q)
            refresh_results(c,i,q,corrected=True)
            fixed+=1
        if fixed:c.execute("update files set state='待核对',checked=0 where id=?",(fid,))
    return dict(fixed=fixed,total=len(issues))
