"""Exercise the actual streamed update, concurrent progress API and desktop UI offline."""
import os,sys,threading,tempfile,time,json,logging
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
release=root/'dist/GitHub'
with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    os.environ.update(STUDY_DATA=str(folder/'data'),PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=tmp)
    import updates,app
    app.timer=lambda:None
    cfg=updates.config()
    latest=cfg['version']
    blob=(release/'zhixu-patch.zip').read_bytes()
    manifest=(release/'update.json').read_bytes()
    assert updates.verify(manifest,cfg)['version']==latest
    updates.ROOT=folder
    (folder/updates.CONFIG).write_text(json.dumps(dict(cfg,version='1.4.0')))
    # A slow transport makes the intermediate byte count deterministic.
    paused=threading.Event()
    resume=threading.Event()
    corrupt=False
    class Response:
        status_code=200
        def __init__(self,url):self.url=url
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_content(self,n):
            if self.url.endswith('/latest'):
                yield json.dumps(dict(tag_name='v'+latest)).encode()
            elif self.url.endswith('update.json'):yield manifest
            else:
                assert self.url.endswith('zhixu-patch.zip')
                if corrupt:
                    yield b'corrupt'
                    return
                yield blob[:len(blob)//2]
                paused.set()
                assert resume.wait(12)
                yield blob[len(blob)//2:]
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    url='http://127.0.0.1:'+str(server.effective_port)+'/'
    try:
        with patch('requests.Session.get',side_effect=lambda url,**kw:Response(url)),\
             patch.object(updates,'desktop_mode',return_value=True),\
             patch.object(updates,'restart_desktop',return_value={'restarting':True}) as restart,\
             sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1280,height=800))
            page.set_default_timeout(6500)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.add_init_script("""const realInterval=window.setInterval
                window.setInterval=(fn,delay,...args)=>{
                 if(delay===600000)window.updateTick=fn
                 return realInterval(fn,delay,...args)
                }""")
            page.goto(url)
            page.wait_for_selector('h1')
            page.evaluate('updateTick()')
            notice=page.locator('#updateNotice')
            expect(notice).to_contain_text('发现新版本 '+latest)
            notice.get_by_role('button',name='下载更新').click()
            assert paused.wait(6)
            dialog=page.locator('#updateDialog')
            expect(dialog).to_be_visible()
            percent=50
            expect(dialog.locator('progress')).to_have_attribute('value',str(percent))
            expect(dialog).to_contain_text(str(percent)+'%')
            expect(dialog).to_contain_text('Gitee')
            assert not restart.called
            page.wait_for_timeout(260)
            page.screenshot(path=str(root/'tests/update-transfer.png'))
            page.set_viewport_size(dict(width=390,height=750))
            page.evaluate("document.documentElement.dataset.theme='dark'")
            assert dialog.evaluate('d=>d.scrollWidth<=d.clientWidth')
            # Cancellation must work while the network thread is blocked.
            pending=folder/updates.PENDING
            dialog.get_by_role('button',name='取消更新').click()
            expect(dialog).to_be_hidden(timeout=2000)
            assert not pending.exists() and not restart.called
            resume.set()
            page.wait_for_timeout(300)
            assert not pending.exists() and not restart.called
            page.locator('.updateShortcut').first.click()
            notice.get_by_role('button',name='下载更新').click()
            expect(dialog).to_contain_text('秒后自动重启')
            dialog.get_by_role('button',name='取消更新').click()
            expect(dialog).to_be_hidden()
            assert not pending.exists() and not restart.called
            page.goto(url+'#settings')
            page.locator('#updateBox').get_by_role('button',name='检查更新').click()
            page.locator('#updateBox').get_by_role('button',name='下载更新').click()
            expect(dialog).to_contain_text('100%')
            expect(dialog).to_contain_text('秒后自动重启')
            page.wait_for_timeout(260)
            page.screenshot(path=str(root/'tests/update-ready.png'))
            dialog.get_by_role('button',name='稍后重启').click()
            page.wait_for_timeout(3300)
            assert not restart.called
            pending=folder/updates.PENDING
            assert (pending/'patch').read_bytes()==blob
            page.locator('#updateBox').get_by_role('button',name='取消更新').click()
            expect(page.locator('#toast')).to_contain_text('已取消更新')
            assert not pending.exists() and not restart.called
            corrupt=True
            page.reload()
            page.locator('#updateBox').get_by_role('button',name='下载更新').click()
            expect(page.locator('#toast')).to_contain_text('未能取得')
            assert not pending.exists() and not restart.called
            corrupt=False
            page.locator('#updateBox').get_by_role('button',name='下载更新').click()
            expect(dialog).to_contain_text('秒后自动重启')
            expect(dialog).to_contain_text('正在重启知序')
            page.wait_for_timeout(300)
            restart.assert_called_once()
            assert not errors,errors
            browser.close()
    finally:
        resume.set()
        server.close()
        logging.shutdown()
print('PASS periodic check, actual received bytes, modal, dark/mobile, defer, corrupted patch, automatic restart')
