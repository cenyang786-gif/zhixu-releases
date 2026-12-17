"""Exercise the real browser transfer queue and import workers with an isolated bank."""
import os,sys,tempfile,threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

class Probe:
    def __init__(self):
        self.lock=threading.Lock()
        self.ready=threading.Event()
        self.release=threading.Event()
        self.active=self.peak=self.calls=0

    @contextmanager
    def enter(self):
        with self.lock:
            self.calls+=1
            self.active+=1
            self.peak=max(self.peak,self.active)
            if self.active==3:self.ready.set()
        try:
            assert self.release.wait(10)
            yield
        finally:
            with self.lock:self.active-=1

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    transfer,parse=Probe(),Probe()
    stage,read=app.stage_file,app.documents.pages
    def staging(f,directory):
        with transfer.enter():return stage(f,directory)
    def reading(path):
        with parse.enter():yield from read(path)

    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw,patch.object(app,'stage_file',staging),patch.object(app.documents,'pages',reading):
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page()
            page.set_default_timeout(6000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://127.0.0.1:'+str(server.effective_port)+'/')
            def click(s):page.get_by_role('button',name=s,exact=True).first.click()
            def file(n):
                return dict(name=f'{n}.txt',mimeType='text/plain',buffer=f'判断题\n1. 测试{n}\n答案：正确'.encode())
            click('导入资料')
            page.set_input_files('#uploads',[file(i) for i in range(5)]+[dict(file(1),name='重复.txt')])
            page.fill('#newName','并行测试')
            for i in range(6):page.locator('.courseInput').nth(i).fill(f'科目{i}')
            click('开始导入')
            assert transfer.ready.wait(5) and transfer.calls==3
            transfer.release.set()
            assert parse.ready.wait(5) and parse.calls==3
            with app.db() as c:
                assert c.execute("select count(*) from files where state='排队中'").fetchone()[0]==2
            parse.release.set()
            expect(page.locator('.fileEntry',has_text='待核对')).to_have_count(5,timeout=12000)
            assert transfer.peak==parse.peak==3 and transfer.calls==6 and parse.calls==5
            assert not app.uploads
            with app.db() as c:
                assert c.execute('select count(*) from banks').fetchone()[0]==1
                assert [(q['body'],q['subject']) for q in app.listing(c)]==[(f'1. 测试{i}',f'科目{i}') for i in range(5)]
            click('添加资料')
            # The folder picker skips unsupported extensions before upload.
            # Fail a supported file at the server so the first token must be cancelled.
            def reject_second(f,directory):
                if f.filename=='6.txt':raise ValueError('模拟上传失败')
                return staging(f,directory)
            page.set_input_files('#uploads',[file(5),file(6)])
            with patch.object(app,'stage_file',reject_second):
                click('开始导入')
                expect(page.locator('#modalMsg')).to_contain_text('模拟上传失败')
                assert not app.uploads
                with app.db() as c:
                    assert c.execute('select count(*) from files').fetchone()[0]==5
            # Retry the same selection without adding duplicate files.
            click('开始导入')
            expect(page.locator('.fileEntry',has_text='待核对')).to_have_count(7,timeout=12000)
            assert not errors,errors
            browser.close()
            print('PASS peak uploads=3, imports=3; queue, ordering, subjects, duplicates, failure and retry')
    finally:
        transfer.release.set()
        parse.release.set()
        app.pool.shutdown(wait=True)
        server.close()
