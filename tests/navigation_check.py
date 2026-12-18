"""Regression for long number grids, independent of the installed study bank."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=folder)
    import app,logging
    app.engine.current={}
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='测试')
        f=app.put(c,'files',name='练习.txt',subject='测试',b=b,state='已核对')
        for n in range(163):
            q=dict(num=str(n+1),body=f'{n+1}. 测试题',type=app.TYPES[2],chapter='',topic='',file=f,page=1,
                   source=dict(file=f,page=1,answer='正确'),answer='正确',status='已确认',review=False,analysis='',candidates=[])
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        runs=[app.newrun(c,dict(mode=m,b=b,subject='测试',minutes=30,count=163))['r']
              for m in ['顺序全量','背题模式','模拟考试']]
    http=app.open_server()
    threading.Thread(target=http.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1366,height=750))
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            def check(number):
                expect(page.locator('.numbers .here[aria-current=step]')).to_have_text(str(number))
                page.wait_for_function('!busy')
                assert page.evaluate("""()=>{
                    const a=document.querySelector('.numbers'),b=a.querySelector('.here')
                    const r=a.getBoundingClientRect(),s=b.getBoundingClientRect()
                    return s.top>=r.top && s.bottom<=r.bottom
                }"""),number
            for run in runs:
                page.goto(f'http://127.0.0.1:{http.effective_port}/#practice/{run}')
                page.wait_for_function('id=>current?.run.id===id',arg=run)
                check(1)
                for n in range(6,127,5):
                    page.keyboard.press('ArrowDown')
                    check(n)
                assert page.locator('.numbers').evaluate('g=>g.scrollTop')>0
                for key,n in [('ArrowRight',127),('ArrowLeft',126),('ArrowUp',121)]:
                    page.keyboard.press(key)
                    check(n)
                page.reload()
                check(121)
                page.locator('.numbers button').last.click()
                check(163)
                page.set_viewport_size(dict(width=390,height=720))
                page.wait_for_timeout(150)
                check(163)
                page.keyboard.press('ArrowLeft')
                check(162)
                page.set_viewport_size(dict(width=1366,height=750))
                page.evaluate("move('read',0)")
                check(1)
            assert not errors,errors
            browser.close()
            print('PASS 163 items: arrows through 126, click, reload, narrow window, practice, memory, exam')
    finally:
        http.close()
        logging.shutdown()
