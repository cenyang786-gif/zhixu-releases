import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    with app.db(True) as c:
        b=app.put(c,'banks',name='临时题库')
        for n in range(2):
            f=app.put(c,'files',b=b,name=f'测试{n}.txt',path=f'{n}.txt',subject='软件工程',state='待核对',report='{}')
            body=f'{n+1}. 测试第{n+1}题____'
            app.put(c,'pages',f=f,p=1,txt='引言\\n'+body+'\\n答案：甲',mode='文本')
            answers=['甲','乙'] if n==0 else ['甲']
            q=dict(num=str(n+1),body=body,page=1,file=f,type='填空题',topic='',chapter='',review=True,
                   status='答案待确认',source=None,answer='',analysis='',
                   candidates=[dict(file=f,page=1,answer=a,analysis='',uncertain=False,method='同题标注') for a in answers])
            i=app.put(c,'questions',b=b,f=f,data=app.dump(q))
        for _ in range(3):
            r=app.put(c,'runs',b=b,mode='顺序全量',started=123,deadline=0,subject='软件工程')
            app.put(c,'items',r=r,n=0,q=1)
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        page.set_default_timeout(4000)
        page.on('pageerror',lambda e:print('JS ERROR',e))
        page.on('console',lambda m:print(m.text) if m.type=='error' else None)
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/#banks')
        page.get_by_text('一键全部核对',exact=False).click()
        page.get_by_text('核对本题').click()
        expect(page.locator('#body')).to_have_value('1. 测试第1题____')
        page.wait_for_selector('#original')
        page.keyboard.press('Escape')
        with app.db() as c:
            assert [x[0] for x in c.execute('select checked from files order by id')]==[0,1]
            assert app.load(app.get(c,'questions',2)['data'])['answer']=='甲'
            assert not app.load(app.get(c,'questions',1)['data'])['answer']
        page.evaluate("go('practice/3')")
        page.fill('.blank','草稿内容')
        page.click('.reviewStatus')
        expect(page.locator('#srcfile')).to_have_value('1')
        expect(page.locator('#body')).to_have_value('1. 测试第1题____')
        page.wait_for_selector('#original')
        page.locator('.candidate').first.click()
        page.get_by_text('保存并返回做题').click()
        expect(page.locator('#work')).to_contain_text('已确认')
        expect(page.locator('.blank')).to_have_value('草稿内容')
        page.evaluate("go('report/1')")
        page.get_by_text('一键全部核对').click()
        expect(page.locator('main')).to_contain_text('已核对 · 批量核对')
        with app.db() as c:
            assert app.get(c,'files',1)['checked']==1
            assert app.load(app.get(c,'questions',1)['data'])['manual']
        browser.close()
    server.close()
    print('PASS batch, conflicts, exact question, draft, return to practice and report')
