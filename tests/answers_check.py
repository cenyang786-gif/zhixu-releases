import os,tempfile,sys,threading,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as temp:
    os.environ.update(STUDY_DATA=temp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,extract,grade,engine
    engine.current={}
    from unittest.mock import patch
    short=dict(type='简答题',body='软件工程的三要素是什么？',answer='方法、工具和过程',analysis='',source={},status='已确认')
    with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'ask') as ask:
        for answer,score in [('开发流程、开发工具和开发方法',100),('开发方法和工具',67),('只要工具就够了',0)]:
            ask.return_value={'可靠':True,'覆盖度':score}
            assert grade.grade(short,answer)['score']==score
            prompt,payload,_=ask.call_args.args
            assert '按语义宽松批改' in prompt and short['answer'] in payload and answer in payload
        ask.return_value={'可靠':False}
        assert grade.grade(short,'不确定')['score'] is None
        assert grade.grade(dict(short,status='答案待确认'),'测试')['score'] is None
        assert ask.call_count==4
        print('PASS short-answer prompt, reference, mock scoring and uncertain fallback')
    def parse(text):
        rows=extract.parse([(text,'文本')],1)['questions']
        assert len(rows)==1,rows
        q=rows[0]
        extract.resolve(q)
        return q
    body='·软件体系结构设计分为______和______。'
    text=body+'\n答案：概要设计（总体设计） 与 详细设计'
    q=parse(text)
    for a,b,expected in [('概要设计','详细设计',100),('总体设计','详细设计',100),('详细设计','概要设计',0),('概要设计','测试',50)]:
        assert grade.grade(q,[a,b])['score']==expected,q
    assert parse(text+'\n答案：甲；乙')['status']=='答案待确认'
    assert parse('单选题\n1. 选择\nA. 甲 B. 乙\n答案：AB')['status']=='答案待确认'
    for s,ty,v in [('单选题\n1. 选择（B）\nA. 甲 B. 乙',0,'B'),('单选题\n1. 选择\nA. 甲 B. 乙\n答案：乙',0,'B'),('判断题\n·测试题\n答案：×',2,'错误'),('判断题\n（1）测试题（√）',2,'正确'),('多选题\n1. 选择\nA. 甲 B. 乙\n答案：Ｂ、Ａ',1,'AB')]:
        x=parse(s)
        assert x['type']==engine.TYPES[ty] and grade.grade(x,v)['score']==100,x
    with app.db(True) as c:
        b=app.put(c,'banks',name='测试')
        f=app.put(c,'files',b=b,name='测试.txt',path='test.txt',subject='测试',state='待核对')
        q.update(answer='',review=True,status='答案待确认',source=None)
        i=app.put(c,'questions',b=b,f=f,data=app.dump(q))
        r=app.put(c,'runs',b=b,mode='顺序全量',started=100,deadline=0)
        app.put(c,'items',r=r,n=0,q=i,draft=app.dump(['概要设计','详细设计']),result=app.dump(dict(status='答案待确认',score=None)),at=123)
    app.init()
    with app.db(True) as c:
        key_text='单选题\n1.正确项是\nA.甲 B.乙\n判断题\n2.描述正确。\n参考答案：1.B 2.正确'
        report=extract.parse([(key_text,'文本')],f)
        for x in report.pop('questions'):
            app.put(c,'questions',b=b,f=f,data=app.dump(x))
        c.execute('update files set report=? where id=?',(app.dump(report),f))
        app.match(c,b)
        assert [app.load(r[0])['answer'] for r in c.execute('select data from questions where id!=? order by id',(i,))]==['B','正确']
    with app.db(True) as c:
        def score():return app.load(c.execute("select result from items where q=?",(i,)).fetchone()[0])['score']
        assert score()==100
        app.edit_answer(c,dict(id=i,answer='甲；乙',r=r,n=0))
        assert score()==0
        app.edit_answer(c,dict(id=i,answer='概要设计（总体设计） 与 详细设计',r=r,n=0))
        assert score()==100
    print('PASS matching, partial scores, aliases, single/multiple/TF, saved attempt repair and regrading')
    with app.db(True) as c:
        for _ in range(3):
            run=app.put(c,'runs',b=b,mode='练习',started=123,deadline=0)
            app.put(c,'items',r=run,n=0,q=i)
        c.execute('update questions set fav=1')
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        page.set_default_timeout(6000)
        page.on('pageerror',lambda error:print('JS ERROR',error))
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/')
        page.wait_for_selector('h1')
        page.evaluate('upload()')
        page.fill('#newName','期末题库')
        page.set_input_files('#uploads',dict(name='工程.txt',mimeType='text/plain',buffer=b'test'))
        page.fill('.courseInput','自选学科')
        page.click('#importAI button')
        page.get_by_role('button',name='返回导入').click()
        page.wait_for_selector('#newName')
        assert page.input_value('#newName')=='期末题库' and page.input_value('.courseInput')=='自选学科'
        assert page.eval_on_selector('#uploads','input=>input.files[0].name')=='工程.txt'
        print('PASS import draft, subjects, file and bank name')
        page.evaluate("go('history')")
        page.wait_for_selector('.runEntry')
        assert page.locator('.runEntry').count()==4
        page.locator('.runEntry .danger').first.click()
        page.get_by_role('button',name='取消').click()
        assert page.locator('.runEntry').count()==4
        page.locator('.runEntry .danger').first.click()
        page.click('.deleteConfirm')
        expect(page.locator('.runEntry')).to_have_count(3)
        page.locator('.runCheck').nth(0).check()
        page.locator('.runCheck').nth(1).check()
        page.click('#deleteSelected')
        page.click('.deleteConfirm')
        expect(page.locator('.runEntry')).to_have_count(1)
        page.check('#selectAllRuns')
        page.click('#deleteSelected')
        page.click('.deleteConfirm')
        page.wait_for_selector('.runEntry',state='detached')
        with app.db() as c:
            assert c.execute('select count(*) from items').fetchone()[0]==0
            assert c.execute('select count(*) from runs').fetchone()[0]==0
            assert tuple(c.execute('select fav,wrong,streak from questions').fetchone())==(1,0,0)
        print('PASS cancel, delete one, batch, clear, preserve favorites')
        browser.close()
    server.close()

