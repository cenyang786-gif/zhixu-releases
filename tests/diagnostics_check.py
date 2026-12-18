"""Test permissions, private recovery and the support dialog without touching installed data."""
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def check(base):
    os.environ.update(STUDY_DATA=str(base/'data'), LOCALAPPDATA=str(base/'profile'),
                      TEMP=str(base), TMP=str(base), PYTHON_DOTENV_DISABLED='1')
    import app
    import diagnostics

    diagnostics.record(logging.INFO, 'diagnostics test started')
    client = app.app.test_client()

    def post(op, /, **data):
        return client.post('/api/'+op, json=data, headers={'X-Study': '1'})

    assert post('appearance', theme='bad', nav='side').status_code == 400
    # Exercise a genuine SQLite read-only error, not a string from a browser mock.
    connect = sqlite3.connect
    def readonly(*args, **kwargs):
        con = connect(app.DB.as_uri()+'?mode=ro', uri=True)
        con.row_factory = sqlite3.Row
        return con

    secret = 'PRIVATE-DRAFT-CONTENT'
    with patch.object(app, 'session', side_effect=PermissionError(13, secret)):
        reply = post('session', r=1, n=0, q=3, op='draft', value=['甲',secret], key='OMIT-KEY')
        assert reply.status_code == 500 and reply.json['code'] == 'permission-denied'
        path = Path(reply.json['recovery_path'])
        assert path.is_relative_to(base) and path.parent.name.startswith('Zhixu-Recovery-')
        assert json.loads(path.read_text('utf8'))['data'] == dict(r=1,n=0,q=3,op='draft',value=['甲',secret])
        assert 'recovery_path' not in post('session', r=1, n=0, op='draft', value=['','']).json
        with patch.object(diagnostics, 'temp_root', return_value=base/'missing'):
            assert post('session', r=1, n=0, op='draft', value=secret).json['recovery_path'] is False

    with patch.object(app.engine, 'configure', side_effect=PermissionError(13, secret)):
        reply = post('connection', action='save', key='OMIT-KEY')
        assert reply.json['code'] == 'permission-denied' and 'recovery_path' not in reply.json
    with patch.object(app.engine, 'configure', side_effect=sqlite3.OperationalError('database is locked')):
        assert post('connection').json['code'] == 'internal-error'

    with app.db(True) as db:
        b = app.put(db, 'banks', name='应急保存测试')
        f = app.put(db, 'files', b=b, name='测试.txt', path='unused', state='已核对', checked=1, subject='测试')
        q = dict(num='1',file=f,page=1,body='说明如何验证草稿。',type='简答题',chapter='',topic='',
                 status='已确认',review=False,candidates=[],answer='示例答案',analysis='',source=dict(file=f,page=1))
        qid = app.put(db, 'questions', b=b, f=f, data=app.dump(q))
    rid = post('new', b=b, mode='顺序全量', subject='测试').json['r']

    server = make_server('127.0.0.1', 0, app.app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(channel='chrome')
            page = browser.new_page()
            page.route('**/api/update', lambda route: route.fulfill(json={'pending':False,'newer':False}))
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            expect(page.get_by_role('heading',name='学习概览')).to_be_visible()
            dialog = page.locator('#supportDialog')
            page.evaluate('(id) => go("practice/"+id)', rid)
            expect(page.locator('#long')).to_be_visible()
            with patch.object(app.sqlite3, 'connect', side_effect=readonly):
                page.locator('#long').fill(secret)
                expect(dialog).to_contain_text('未保存的输入已暂存')
                snapshot = Path(dialog.locator('pre').first.text_content())
                assert json.loads(snapshot.read_text('utf8'))['data'] == dict(r=rid,n=0,q=qid,op='draft',value=secret)
                dialog.get_by_role('button',name='知道了').click()
                # Keep read access for the real interface while refusing write transactions.
                page.evaluate("async () => {try{await api('appearance',{theme:'dark',nav:'top'})}catch{}}")
                expect(dialog).to_contain_text('请使用管理员权限启动')
                expect(dialog).to_contain_text('请将以下 log 文件发送给开发者')
                expect(dialog).to_contain_text('recovery.json')
                dialog.get_by_role('button',name='知道了').click()
                expect(dialog).not_to_be_visible()
                with patch.object(diagnostics, 'temp_root', return_value=base/'missing'):
                    page.evaluate("async () => {try{await api('appearance',{theme:'dark',nav:'top'})}catch{}}")
                    expect(dialog).to_contain_text('应急保存失败')
                    expect(dialog).not_to_contain_text('recovery.json')
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
    log = Path(diagnostics.log_path()).read_text('utf8')
    assert all(level in log for level in (' INFO ', ' WARNING ', ' ERROR '))
    assert 'SQLITE_READONLY' in log and secret not in log and 'OMIT-KEY' not in log


with tempfile.TemporaryDirectory(prefix='zhixu-diagnostics-check-') as root:
    try:
        check(Path(root))
    finally:
        logging.shutdown()
print('PASS: diagnostics, SQLite permissions, private recovery and support dialog')
