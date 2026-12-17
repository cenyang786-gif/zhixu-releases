import tempfile,zipfile,subprocess,os,sys,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
dist=root/'dist'
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as temp:
    os.environ.update(PYTHON_DOTENV_DISABLED='1',STUDY_DATA=str(Path(temp)/'db'),PORT='0')
    import updates,app,engine
    engine.current={}
    target=updates.config()['version']
    live='--live' in sys.argv
    for name in ['知序刷题-1.3.2-Windows-x64.zip' if live else '知序刷题-1.3.0-Windows-x64.zip']:
        with zipfile.ZipFile(dist/name) as z:
            assert not any('/data/' in n or n.endswith(('/.env','.dpapi','.sqlite3','.log')) for n in z.namelist())
            z.extractall(temp)
    place=Path(temp)/'知序刷题'
    updates.ROOT=place
    (place/'.env').write_text('TEST=kept')
    (place/'data').mkdir()
    (place/'data'/'marker').write_text('kept')
    cfg=updates.config()
    if not live:cfg.update(repo='')
    (place/updates.CONFIG).write_text(json.dumps(cfg))
    def get(repo,asset,limit):
        assert repo=='example/zhixu'
        return (dist/'GitHub'/asset).read_bytes()
    import contextlib
    with contextlib.nullcontext() if live else patch.object(updates,'fetch',get):
        # The exam worker otherwise reopens SQLite during temporary folder cleanup.
        with patch.object(app,'timer',lambda:None):
            server=app.open_server()
        threading.Thread(target=server.run,daemon=True).start()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page()
            page.on('pageerror',lambda e:print(e))
            page.goto('http://127.0.0.1:'+str(server.effective_port)+'/#settings')
            if not live:page.fill('#updateRepo','example/zhixu')
            page.get_by_text('检查更新',exact=True).click()
            page.get_by_text('下载更新',exact=True).wait_for()
            page.locator('#updateBox').locator('..').screenshot(path=str(root/'tests/offer-update.png'))
            page.get_by_text('下载更新',exact=True).click()
            expect(page.locator('#updateBox')).to_contain_text('重启后生效')
            page.locator('#updateBox').locator('..').screenshot(path=str(root/'tests/finish-update.png'))
            browser.close()
        server.close()
    pending=place/updates.PENDING
    raw=(pending/'manifest').read_bytes()
    bad=json.loads(raw)
    bad['signature']='AA=='
    try:updates.verify(json.dumps(bad),cfg)
    except ValueError:pass
    else:raise AssertionError('invalid signature accepted')
    blob=(pending/'patch').read_bytes()
    try:updates.validate(updates.verify(raw,cfg),blob[:-1])
    except ValueError:pass
    else:raise AssertionError('invalid hash accepted')
    (place/'static/app.js').write_text('old')
    si=subprocess.STARTUPINFO()
    si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow=0
    subprocess.run([str(place/'知序刷题.exe'),'--smoke'],cwd=place,startupinfo=si,check=True,timeout=45)
    report=(place/'desktop-test.log').read_text('utf-8-sig')
    print(report)
    assert report.startswith('PASS') and updates.config()['version']==target
    assert (place/'static/app.js').read_bytes()==(root/'static/app.js').read_bytes()
    assert not pending.exists()
    assert (place/'.env').read_text()=='TEST=kept' and (place/'data/marker').read_text()=='kept'
    print('PASS', 'public' if live else 'mock GitHub', 'signature, integrity, bridge, restart, files and private settings')
