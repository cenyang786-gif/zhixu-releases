"""A finished run must not promote unrelated history to the live banner."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='测试题库')
        f=app.put(c,'files',b=b,name='测试.txt',path='测试.txt',subject='软件工程',state='已核对',checked=1)
        q=dict(file=f,body='测试题',page=1,num='1',chapter='',topic='',type='判断题',
               answer='正确',analysis='',source=dict(file=f,page=1,answer='正确',method='同题标注'),
               status='已确认',review=False,candidates=[])
        app.put(c,'questions',b=b,f=f,data=app.dump(q))
        def create(mode,**kw):
            return app.newrun(c,dict(b=b,subject='软件工程',mode=mode,**kw))['r']
        old=create('顺序全量')
        recent=create('专项 · 判断题')
        memory=create('背题模式')
    app.session(dict(r=old,op='draft',value='正确'))
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page()
            page.set_default_timeout(4500)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False,version='1.3.10')))
            url='http://127.0.0.1:'+str(server.effective_port)+'/'
            def click(label):page.get_by_role('button',name=label,exact=True).first.click()
            def quiet(title):
                expect(page.locator('h1')).to_have_text(title)
                expect(page.locator('.resumeBar,.resumeSide')).to_have_count(0)
            def open_run(r):
                page.goto(url+'#practice/'+str(r))
                expect(page.locator('#work')).to_be_visible()
            page.goto(url)
            quiet('学习概览')
            open_run(recent)
            page.locator('input[value="错误"]').check()
            click('返回题库')
            expect(page.locator('.resumeBar')).to_contain_text('专项 · 判断题')
            expect(page.locator('.resumeSide')).to_be_visible()
            click('返回做题')
            expect(page.locator('input[value="错误"]')).to_be_checked()
            click('结束做题')
            page.locator('#decision .primary').click()
            expect(page.locator('main')).to_contain_text('本轮练习报告')
            click('返回题库')
            quiet('测试题库')
            click('首页')
            quiet('学习概览')
            page.reload()
            quiet('学习概览')
            click('学习记录')
            quiet('学习记录')
            page.locator('.runEntry .list').filter(has_text='顺序全量').click()
            expect(page.locator('input[value="正确"]')).to_be_checked()
            click('提交答案')
            expect(page.locator('main')).to_contain_text('本轮练习报告')
            click('返回题库')
            quiet('测试题库')
            with app.db(True) as c:
                unfinished=create('随机全量')
            open_run(memory)
            click('结束背题')
            page.locator('#decision .primary').click()
            quiet('测试题库')
            with app.db(True) as c:
                exam=create('模拟考试',minutes=10,count=1)
            page.reload()
            expect(page.locator('.resumeBar')).to_contain_text('正在考试')
            click('返回做题')
            expect(page.locator('#clock')).to_be_visible()
            click('交卷')
            page.locator('#decision .primary').click()
            expect(page.locator('main')).to_contain_text('考试报告')
            click('返回题库')
            quiet('测试题库')
            assert not errors,errors
            browser.close()
        with app.db() as c:
            assert all(app.get(c,'runs',r)['done'] for r in [old,recent,memory,exam])
            assert not app.get(c,'runs',unfinished)['done']
            assert app.load(c.execute('select draft from items where r=?',(recent,)).fetchone()[0])=='错误'
        print('PASS explicit end, auto-complete, history, drafts, reload, memory, live exam and hand-in')
    finally:
        server.close()
