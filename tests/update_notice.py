"""Offline UI tests with a fake update API and a throwaway library."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine,updates
    engine.current={}
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='数学')
        f=app.put(c,'files',b=b,name='示例.txt',path='example.txt',subject='数学',state='已核对',checked=1)
        q=dict(file=f,body='示例',page=1,num='1',chapter='',topic='',type='判断题',answer='正确',analysis='',source=dict(file=f,page=1),status='已确认',review=False,candidates=[])
        app.put(c,'questions',b=b,f=f,data=app.dump(q))
        r=app.newrun(c,dict(b=b,mode='模拟考试',count=1,minutes=10))['r']
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    url='http://127.0.0.1:'+str(server.effective_port)+'/'
    state=dict(repo=updates.GITHUB,gitee=updates.GITEE,version='1.3.4',pending=False)
    calls=[]
    def intercept(route):
        request=route.request.post_data_json
        action=request['action']
        calls.append(action)
        if action=='restart':
            assert state['pending']
            return route.fulfill(json={'restarting':True})
        if action=='check':
            if not online:return route.fulfill(status=400,json=dict(error='网络不可用'))
            return route.fulfill(json=dict(**state,newer=True,source='Gitee',latest='1.3.5',size=185000,full=False,fullUrl='https://example.invalid/'))
        if action=='download':
            assert request['version']=='1.3.5'
            state['pending']=True
        return route.fulfill(json=state)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        page.set_default_timeout(6000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',intercept)
        online=True
        page.goto(url+'#practice/'+str(r))
        expect(page.locator('#clock')).to_be_visible()
        page.wait_for_selector('body.hasUpdate')
        expect(page.locator('#updateNotice')).to_have_count(0)
        page.get_by_role('button',name='首页',exact=True).click()
        box=page.locator('#updateNotice')
        expect(box).to_contain_text('发现新版本 1.3.5')
        assert calls==['state','check'],calls
        assert page.locator('nav button:last-child').evaluate("el=>getComputedStyle(el,'::after').width")=='9px'
        page.get_by_role('button',name='导入资料',exact=True).click()
        expect(box).to_be_hidden()
        page.keyboard.press('Escape')
        expect(box).to_be_visible()
        box.get_by_text('稍后提醒').click()
        page.get_by_role('button',name='设置',exact=True).click()
        expect(page.locator('#updateBox')).to_contain_text('发现新版本 1.3.5')
        page.get_by_role('button',name='首页',exact=True).click()
        expect(box).to_have_count(0)
        page.locator('.updateShortcut').click()
        expect(box).to_be_visible()
        page.reload()
        expect(box).to_be_visible()
        page.set_viewport_size(dict(width=390,height=844))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        box.get_by_text('下载更新').click()
        expect(box).to_contain_text('更新已就绪')
        assert calls.count('download')==1
        box.get_by_text('知道了').click()
        expect(box).to_have_count(0)
        state['desktop']=True
        page.reload()
        expect(box.get_by_text('立即重启')).to_be_visible()
        box.get_by_text('稍后重启').click()
        page.set_viewport_size(dict(width=1300,height=880))
        page.get_by_role('button',name='设置',exact=True).click()
        page.locator('#updateBox').get_by_role('button',name='立即重启',exact=True).click()
        expect(page.locator('#toast')).to_contain_text('模拟考试还在进行')
        assert 'restart' not in calls
        with app.db(True) as c:c.execute('update runs set done=1 where id=?',(r,))
        page.evaluate('render(true)')
        page.locator('#updateBox').get_by_role('button',name='立即重启',exact=True).click()
        page.wait_for_timeout(250)
        assert calls.count('restart')==1
        state['pending']=False
        online=False
        page.reload()
        page.wait_for_timeout(2200)
        assert calls[-1]=='check'
        expect(page.locator('#toast.show, #updateNotice, body.hasUpdate')).to_have_count(0)
        assert not errors,errors
        browser.close()
    server.close()
print('PASS startup, badge, exam and modal suppression, later, settings, mobile, download, restart advice and offline')
