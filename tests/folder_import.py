"""Drag real folders through Chromium's native file drag and the directory picker."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    os.environ.update(STUDY_DATA=str(base/'data'),PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    app.timer=lambda:None
    engine.current={}
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    folder=base/'期末复习'
    for subject in ('数学','软件工程'):
        d=folder/subject
        d.mkdir(parents=True)
        (d/'练习.TXT').write_text('判断题\n1. '+subject+' 测试。\n答案：正确',encoding='utf8')
    (folder/'~$草稿.docx').write_bytes(b'bad')
    (folder/'说明.zip').write_bytes(b'bad')
    (folder/'.hidden').mkdir()
    (folder/'.hidden'/'skip.txt').write_bytes(b'bad')
    extra=base/'补充.txt'
    extra.write_text('判断题\n1. 额外内容。\n答案：错误',encoding='utf8')
    many=base/'多文件'
    many.mkdir()
    for n in range(108):(many/f'第{n}份.txt').write_text(str(n))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1150,height=910))
        page.set_default_timeout(6000)
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:'+str(server.effective_port))
        cdp=page.context.new_cdp_session(page)
        def drop(selector,*paths):
            box=page.locator(selector).bounding_box()
            for event in ['dragEnter','dragOver','drop']:
                cdp.send('Input.dispatchDragEvent',dict(type=event,x=box['x']+14,y=box['y']+18,
                    data=dict(items=[],files=[str(p) for p in paths],dragOperationsMask=1)))
        def click(label):page.get_by_role('button',name=label,exact=True).first.click()
        fields=page.locator('.courseInput')
        drop('#hero',many)
        expect(fields).to_have_count(108)
        expect(page.locator('#newName')).to_have_value('多文件')
        page.keyboard.press('Escape')
        click('导入资料')
        page.locator('#folderUploads').set_input_files(folder)
        expect(fields).to_have_count(2)
        expect(page.locator('#newName')).to_have_value('期末复习')
        page.keyboard.press('Escape')
        click('导入资料')
        page.locator('#newName').fill('我的复习资料')
        drop('.drop',folder,extra)
        expect(fields).to_have_count(3)
        expect(page.locator('#scanNote')).to_contain_text('已跳过')
        expect(page.locator('#newName')).to_have_value('我的复习资料')
        for name in ('数学','软件工程'):
            row=page.locator('.courseFile').filter(has_text='期末复习/'+name)
            row.locator('input').fill(name)
        page.locator('.courseFile').filter(has_text='补充').locator('button').click()
        expect(fields).to_have_count(2)
        page.locator('.drop').screenshot(path=str(root/'tests/folder-preview.png'))
        page.locator('#importAI button').click()
        click('返回导入')
        expect(fields).to_have_count(2)
        expect(page.locator('#newName')).to_have_value('我的复习资料')
        assert page.eval_on_selector('#uploads','input=>input.files.length')==2
        page.set_viewport_size(dict(width=360,height=720))
        assert page.locator('#modal').evaluate('m=>m.scrollWidth<=m.clientWidth')
        with page.expect_response('**/upload') as response:
            click('开始导入')
        assert response.value.ok,response.value.text()[:300]
        with app.db() as c:
            rows=c.execute('select name,subject,path from files').fetchall()
            assert len(rows)==2
            assert {r['subject'] for r in rows}=={'数学','软件工程'}
            for r in rows:
                assert r['name']=='练习.TXT'
                assert r['subject'] in (base/'data'/r['path']).read_text(encoding='utf8')
        assert extra.is_file() and not errors,errors
        browser.close()
    server.close()
    app.pool.shutdown(wait=True)
print('PASS folder drag across batches, picker, nested folders, same filenames, exclusions, per-row removal and subjects')
