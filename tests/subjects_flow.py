"""Standalone regression test. No real bank, user secrets or cloud connection."""
import os,sys,tempfile,time,threading,sqlite3,logging
from pathlib import Path
from collections import Counter
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server
from werkzeug.datastructures import MultiDict
from io import BytesIO
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
tmp=tempfile.TemporaryDirectory()
os.environ['STUDY_DATA']=tmp.name
os.environ['PYTHON_DOTENV_DISABLED']='1'
for name in ['DEEPSEEK_API_KEY','AI_KEY','STUDY_AI_DPAPI']:os.environ.pop(name,None)
import app,subjects
logging.getLogger("werkzeug").setLevel(logging.ERROR)
assert not app.engine.current
assert subjects.infer('高等数学期末.docx')[0]=='高等数学'
assert subjects.infer('资料.pdf','课程名称：材料力学')[0]=='材料力学'
assert subjects.infer('资料.pdf','子网掩码 拥塞控制 路由协议')[0]=='计算机网络'
assert subjects.infer('模拟卷.pdf')[0]=='未分类'
client=app.app.test_client()
def req(op,/,err=False,**data):
    r=client.post('/api/'+op,json=data,headers={'X-Study':'1'})
    assert r.status_code==(400 if err else 200),(op,r.status_code,r.text[:300])
    return r.json
def upload(items,b=0):
    d=MultiDict([('files',(BytesIO(text.encode()),name)) for name,text in items])
    d.add('b',str(b))
    r=client.post('/upload',data=d,headers={'X-Study':'1'})
    assert r.status_code==200
    deadline=time.monotonic()+12
    while True:
        states=[f['state'] for f in req('state')['files'] if f['id'] in r.json['ids']]
        if len(states)==len(r.json['ids']) and all(s=='待核对' for s in states):break
        assert '解析失败' not in states and time.monotonic()<deadline,states
        time.sleep(.05)
    return r.json['b']

def old_schema():
    # Recreate a pre-upgrade database with two files, an answer and a favourite.
    with app.db(True) as c:
        for t,k in [('files','subject'),('files','subject_reason'),('questions','subject_override'),('runs','subject')]:
            c.execute(f'alter table {t} drop column {k}')
        b=app.put(c,'banks',name='旧题库',time=1)
        for name in ['虚拟化单选.docx','软件工程（重塑版）(2).docx']:
            f=app.put(c,'files',name=name,b=b,state='待核对',path='demo')
            q=app.put(c,'questions',b=b,f=f,fav=1,data=app.dump({'file':f,'body':'1. 测试','type':'判断题','num':'1','candidates':[]}))
        r=app.put(c,'runs',b=b,mode='顺序全量',started=1,deadline=0)
        app.put(c,'items',r=r,n=0,q=q,result='{"score":100}',at=1)
    app.init();app.init()
    s=req('state')
    assert [x['subject'] for x in s['questions']]==['虚拟化','软件工程'] and s['questions'][-1]['fav']==1
    assert s['runs'][0]['subject']=='软件工程' and s['questions'][-1]['correct']==1
    assert len(list(Path(tmp.name,'backups').glob('*.sqlite3')))==1
    req('bank',act='delete',b=b)
    print('old schema, migration, backup and history OK')
old_schema()
courses=['虚拟化','软件工程','软件体系结构']
files=['虚拟化简答题.txt','软件工程（重塑版）(2).txt','软件体系结构 复习作业.txt','虚拟化单选.txt','虚拟化多选.txt']
contents=['简答题\n1. 简述测试内容。\n答案：例一','判断题\n1. 工程问题。\n参考答案\n1. 正确','判断题\n1. 架构问题。\n参考答案\n1. 错误','单项选择题\n1. 单选？\nA. 甲 B. 乙\n答案：A','多项选择题\n2. 多选？\nA. 甲 B. 乙\n答案：AB']
b=upload(zip(files,contents))
s=req('state')
rows=s['questions']
assert Counter(q['subject'] for q in rows)==Counter({'虚拟化':3,'软件工程':1,'软件体系结构':1}),rows
assert req('new',b=b,mode='顺序全量',err=True)
assert req('new',b=b,mode='顺序全量',subject='*')
for mode in ['顺序全量','随机全量','错题优先全量','模拟考试','按条件练习','未做题目']:
    run=req('new',b=b,mode=mode,subject='虚拟化',count=3,minutes=20)['r']
    for n in range(3):
        page=req('session',r=run,n=n)
        assert page['q']['subject']=='虚拟化' and len(page['nav'])==3
    if mode=='模拟考试':
        assert not page['ref']
        assert '交卷' in req('bank',act='delete',b=b,err=True)['error']
        pending_exam=run
for label,answer in [('软件工程','正确'),('软件体系结构','错误')]:
    row=next(q for q in rows if q['subject']==label)
    assert req('detail',id=row['id'])['answer']==answer
    run=req('new',b=b,mode='顺序全量',subject=label)['r']
    page=req('session',r=run,op='submit',value='错误')
    assert len(page['nav'])==1 and page['result']['score']==(100 if answer=='错误' else 0)
q=next(q for q in rows if q['subject']=='软件工程')
req('flag',id=q['id'],k='fav')
for mode in ['智能复习','错题重做','收藏题目','历史错题']:
    assert req('new',b=b,mode=mode,subject='软件工程')
    req('new',b=b,mode=mode,subject='虚拟化',err=True)
req('subject',q=q['id'],name='手工分类')
r=next(x for x in req('state')['questions'] if x['id']==q['id'])
assert r['subject']=='手工分类' and r['errors']==1 and r['fav'] and r['wrong']
assert req('detail',id=r['id'])['answer']=='正确'
req('subject',q=q['id'],name='')
req('subject',f=q['file'],name='测试学科')
assert req('new',b=b,mode='错题重做',subject='测试学科')
req('subject',f=q['file'],name='')
req('session',r=pending_exam,op='finish')
req('bank',act='delete',b=b)
print('all modes, isolation, matching, file/question moves OK')
srv=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=srv.serve_forever,daemon=True).start()
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    t=browser.new_page(viewport={'width':1340,'height':880})
    t.set_default_timeout(4800)
    errors=[]
    t.on('pageerror',lambda e:errors.append(str(e)))
    t.goto('http://127.0.0.1:'+str(srv.server_port))
    def click(label):t.get_by_role('button',name=label,exact=True).first.click()
    click('导入资料')
    t.locator('#uploads').set_input_files([dict(name=name,mimeType='text/plain',buffer=body.encode()) for name,body in zip(files,contents)])
    expect(t.locator('.courseInput').first).to_have_value('虚拟化')
    assert t.locator('.courseInput').evaluate_all('xs=>xs.map(x=>x.value)')==courses+['虚拟化','虚拟化']
    t.locator('#newName').fill('期末复习')
    click('开始导入')
    expect(t.locator('.fileEntry').filter(has_text='待核对')).to_have_count(5,timeout=12000)
    assert t.locator('.courseCard').count()==4
    t.screenshot(path=str(root/'tests/subjects.png'))
    t.locator('.courseCard',has_text='虚拟化').click()
    assert t.locator('.qrow').count()==3
    click('开始练习')
    assert t.locator('#runSubject').input_value()=='虚拟化'
    t.locator('#startAction button').click()
    t.wait_for_selector('#work')
    assert t.locator('.numbers button').count()==3
    click('返回题库')
    t.locator('.courseCard',has_text='软件体系结构').click()
    click('模拟考试')
    assert t.locator('#runSubject').input_value()=='软件体系结构'
    click('开始考试')
    t.wait_for_selector('#clock')
    assert t.locator('.numbers button').count()==1
    click('返回题库')
    t.wait_for_selector('.courseCard')
    click('全部题目')
    t.locator('#subjectFilter').select_option('软件工程')
    assert t.locator('.qrow').count()==1
    click('调整学科')
    t.locator('#courseName').fill('自定义')
    click('保存')
    t.locator('.qrow',has_text='自定义').first.wait_for()
    t.set_viewport_size({'width':390,'height':840})
    t.evaluate("go('bank/'+S.banks[0].id)")
    t.wait_for_selector('.courseCard')
    assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    browser.close()
    print('upload, cards, exam, filters, manual override and mobile OK')
srv.shutdown()
app.pool.shutdown(wait=True)
tmp.cleanup()

