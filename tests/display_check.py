"""Exercise appearance persistence and smart review using synthetic questions."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
import os,sys,tempfile,threading
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as db:
    os.environ.update(STUDY_DATA=db,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习资料')
        f=app.put(c,'files',b=b,name='练习.txt',path='练习.txt',subject='软件工程',state='已核对',checked=1)
        for n in range(150):
            short=n<18
            q=dict(file=f,num=str(n+1),body='简述软件设计的两个阶段。' if short else '例题',type='简答题' if short else '判断题',
                   answer='概要设计、详细设计' if short else '正确',chapter='设计' if short else '测试',page=1,topic='',
                   analysis='',source=dict(file=f,page=1),review=False,status='已确认',candidates=[])
            app.put(c,'questions',b=b,f=f,data=app.dump(q),wrong=int(n<133),focus=int(n>70),master=int(n>95))
    def start():
        srv=app.open_server()
        threading.Thread(target=srv.run,daemon=True).start()
        return srv,'http://127.0.0.1:'+str(srv.effective_port)
    srv,url=start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1240,height=890))
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False,version='1.3.6')))
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(5000)
        page.goto(url)
        def click(name):page.get_by_role('button',name=name,exact=True).first.click()
        def snap(name):
            page.mouse.move(0,0)
            page.wait_for_timeout(260)
            page.screenshot(path=str(root/'tests'/('display-'+name+'.png')))
        def check_main_pages(layout):
            for label in ['我的题库','全部题目','收藏夹','不会的题','已掌握','学习记录','连接 AI','设置','错题本','首页']:
                page.locator('nav').get_by_text(label,exact=True).click()
                expect(page.locator('h1')).to_have_text('学习概览' if label=='首页' else label)
                expect(page.locator('.pageBack')).to_have_count(0)
                expect(page.locator('.pageNavigation')).to_have_count(int(label!='首页'))
                if label!='首页':expect(page.locator('.pageHome')).to_have_text('回到首页')
                if label=='错题本':
                    snap('wrong-'+layout)
                    click('下一页')
                    expect(page.locator('.pageBack')).to_have_count(0)
                    expect(page.get_by_role('button',name='上一页',exact=True)).to_be_visible()
                    click('上一页')
                    click('易错题 · 0')
                    expect(page.locator('.pageBack')).to_have_text('返回上一页')
                    click('返回上一页')
                    expect(page.locator('h1')).to_have_text('错题本')
                    expect(page.locator('.pageBack')).to_have_count(0)
            expect(page.locator('.pageNavigation')).to_have_count(0)
        def sizes():
            for w,h in [(1440,900),(1300,800),(1155,700),(1024,600),(951,840),(390,800),(320,640)]:
                page.set_viewport_size(dict(width=w,height=h))
                assert page.evaluate("""()=>{const el=document.querySelector('#sidebar'),logo=el.querySelector('.logo')
                  return document.documentElement.scrollWidth<=innerWidth && logo.offsetHeight<84 &&
                     logo.scrollWidth<=logo.clientWidth && el.scrollWidth<=el.clientWidth+1}"""),w
        expect(page.locator('.logo')).to_be_visible()
        sizes()
        page.set_viewport_size(dict(width=1150,height=790))
        check_main_pages('side')
        snap('side')
        click('切换到顶部导航')
        click('切换到黑夜模式')
        expect(page.locator('html')).to_have_attribute('data-nav','top')
        expect(page.locator('html')).to_have_attribute('data-theme','dark')
        sizes()
        page.set_viewport_size(dict(width=1370,height=810))
        check_main_pages('top')
        snap('dark')
        page.evaluate('savingAppearance')
        srv2,url2=start()
        page.goto(url2+'/#settings')
        expect(page.locator('[data-choice=dark]')).to_have_attribute('aria-pressed','true')
        expect(page.locator('[data-choice=top]')).to_have_attribute('aria-pressed','true')
        click('左侧导航')
        click('白天模式')
        page.evaluate('savingAppearance')
        page.reload()
        expect(page.locator('[data-choice=side]')).to_have_attribute('aria-pressed','true')
        click('黑夜模式')
        click('顶部导航')
        click('首页')
        page.evaluate("setup(1,'智能复习','软件工程')")
        page.select_option('#ty','简答题')
        expect(page.locator('#manualRange')).to_be_hidden()
        expect(page.locator('#rangeInfo')).to_contain_text('共 18 题 · 待复习 0 题')
        page.select_option('#ch','测试')
        expect(page.locator('#rangeInfo')).to_contain_text('没有交集')
        page.select_option('#ch',index=0)
        expect(page.locator('#rangeInfo')).to_contain_text('共 18 题 · 待复习 0 题')
        page.locator('#modal').screenshot(path=str(root/'tests/display-range.png'))
        click('改为普通练习')
        page.locator('#startAction button').click()
        expect(page.locator('.numbers button')).to_have_count(18)
        page.locator('#long').fill('保留答案')
        click('切换到左侧导航')
        click('切换到白天模式')
        expect(page.locator('#long')).to_have_value('保留答案')
        click('标记不会')
        expect(page.locator('[data-mark=focus]')).to_have_attribute('aria-pressed','true')
        click('切换模式')
        page.locator('#mode input[value=智能复习]').check()
        page.select_option('#ty','简答题')
        expect(page.locator('#rangeInfo')).to_contain_text('共 18 题 · 待复习 1 题')
        click('开始复习')
        expect(page.locator('.numbers button')).to_have_count(1)
        assert not errors,errors
        browser.close()
        srv2.close()
    srv.close()
print('PASS layout sizes, theme persistence across ports, practice draft, filters, 18 short questions and 1 due')
