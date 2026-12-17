"""Regression tests for narrow navigation, button motion and answer preservation."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    app.timer=lambda:None
    with app.db(True) as db:
        b=app.put(db,'banks',name='期末复习')
        f=app.put(db,'files',b=b,name='测试.txt',path='sample.txt',subject='软件工程',state='已核对',checked=1)
        for n in range(1002):
            ty='画图题' if n==1 else '简答题'
            data=dict(file=f,num=str(n+1),page=1,chapter='软件设计',type=ty,topic='',body='软件设计分为哪两个阶段？',answer='概要设计、详细设计',analysis='',status='已确认',review=False,source=dict(file=f,page=1))
            app.put(db,'questions',b=b,f=f,data=app.dump(data),wrong=int(n<133),focus=int(n>1),master=int(n in [4,5]))
        run=app.newrun(db,dict(b=b,mode='顺序全量'))['r']
    srv=app.open_server()
    threading.Thread(target=srv.run,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1024,height=700))
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
        page.goto('http://127.0.0.1:'+str(srv.effective_port)+'/#wrong')
        expect(page.locator('nav .active b')).to_have_text('133')
        expect(page.locator('[data-count=focus]')).to_have_text('1000')
        for width,height in [(951,560),(1024,860),(1160,680),(1161,550),(1440,900),(390,780),(320,600)]:
            page.set_viewport_size(dict(width=width,height=height))
            assert page.evaluate("""() => [...document.querySelectorAll('nav button')].every(el=>{
             const label=el.querySelector('span'), b=el.querySelector('b')
             if(!label||label.offsetHeight>26||el.scrollWidth>el.clientWidth)return false
             if(!b)return true
             const l=label.getBoundingClientRect(), r=b.getBoundingClientRect()
             return r.height<=24 && r.left>=l.right && Math.abs(r.top-l.top)<3 && r.right<=el.getBoundingClientRect().right
            })"""),width
            if width==1024:page.locator('nav').screenshot(path=str(root/'tests/sidebar-preview.png'))
        page.set_viewport_size(dict(width=1250,height=806))
        page.evaluate("r=>go('practice/'+r)",run)
        actions=page.locator('.markActions')
        expect(actions).to_be_visible()
        page.locator('#long').fill('概要设计')
        page.evaluate("""() => {
            window.orig=document.querySelector('#long')
            window.motion=[]
            document.addEventListener('animationstart',e=>window.motion.push(e.animationName))
        }""")
        for key in ('fav','master','focus'):
            btn=actions.locator('[data-mark='+key+']')
            btn.click()
            expect(btn).to_have_attribute('aria-pressed','true')
            assert page.evaluate("orig===document.querySelector('#long') && orig.value==='概要设计'")
        page.wait_for_function("['starPop','flagWave','checkPop'].every(n=>motion.includes(n))")
        expect(page.locator('[data-count=focus]')).to_have_text('1001')
        expect(page.locator('[data-count=master]')).to_have_text('3')
        page.wait_for_timeout(500)
        actions.screenshot(path=str(root/'tests/marks-preview.png'))
        for width in [1160,951,720,390,360,320]:
            page.set_viewport_size(dict(width=width,height=720))
            assert actions.evaluate("""el=>el.scrollWidth<=el.clientWidth && [...el.children].every(b=>b.scrollWidth<=b.clientWidth && b.querySelector('span').offsetHeight<24)"""),width
        page.emulate_media(reduced_motion='reduce')
        page.evaluate("window.motion=[]")
        actions.locator('[data-mark=fav]').click()
        expect(actions.locator('[data-mark=fav]')).to_have_attribute('aria-pressed','false')
        page.wait_for_timeout(100)
        assert not page.evaluate("motion.length")
        page.set_viewport_size(dict(width=1200,height=780))
        page.get_by_role('button',name='下一题',exact=True).click()
        page.wait_for_selector('#board')
        page.locator('#board').click(position=dict(x=50,y=40))
        page.evaluate("window.canvasBefore=document.querySelector('#board')")
        actions.locator('[data-mark=focus]').click()
        expect(actions.locator('[data-mark=focus]')).to_have_attribute('aria-pressed','true')
        assert page.evaluate("canvasBefore===document.querySelector('#board') && stack.length>0")
        assert not errors,errors
        browser.close()
    srv.close()
print('PASS 133/1000 counts, responsive marks, chosen states, animations, reduced motion, draft and drawing')
