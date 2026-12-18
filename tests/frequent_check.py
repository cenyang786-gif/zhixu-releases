"""Repeated errors across runs and retries, using a disposable database."""
import logging,os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=folder)
    import app
    app.timer=lambda:None
    app.engine.current={}
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习')
        f=app.put(c,'files',name='计算机基础.txt',subject='计算机基础',b=b,state='已核对',checked=1)
        for n,body in enumerate(['鼠标是输入设备。','键盘属于输入设备。','处理器可以执行指令。']):
            q=dict(num=str(n+1),body=body,type=app.TYPES[2],chapter='',topic='',file=f,page=1,
                   source=dict(file=f,page=1,answer='正确',method='同题标注'),answer='正确',status='已确认',
                   review=False,analysis='',candidates=[])
            app.put(c,'questions',b=b,f=f,data=app.dump(q),fav=1,focus=int(n==0))
    client=app.app.test_client()
    def post(endpoint,**data):
        rsp=client.post('/api/'+endpoint,json=data,headers={'X-Study':'1'})
        assert rsp.status_code==200,rsp.json
        return rsp.json
    def start(mode,qid=1):
        return post('new',b=b,mode=mode,id=qid,minutes=10,count=1)['r']
    def answer(r,value='错误'):
        return app.session(dict(r=r,op='submit',value=value))['q']
    def state(qid=1):
        return next(q for q in post('state')['questions'] if q['id']==qid)
    def reset(r):
        app.session(dict(r=r,op='reset-item'))
    a=start('收藏题目')
    assert not answer(a)['frequent']
    assert answer(a)['mistakes']==1
    b_run=start('不会的题')
    assert answer(b_run)['frequent']
    post('cause',r=b_run,n=0,cause='标准答案有误')
    assert state()['mistakes']==1 and not state()['frequent']
    post('cause',r=b_run,n=0,cause='自己做错')
    c_run=start('错题重做')
    assert answer(c_run)['mistakes']==3
    reset(c_run)
    assert state()['frequent'] and answer(c_run)['mistakes']==4
    post('delete-runs',ids=[c_run])
    assert state()['mistakes']==2
    repeat=start('单题练习',2)
    for i in range(3):
        if i:reset(repeat)
        assert answer(repeat)['mistakes']==i+1
    assert not state(2)['focus'] and state(2)['level']=='重点复习'
    for mode in ('重点复习','易错题','智能复习'):
        assert app.session(dict(r=start(mode,None)))['q']['id']==2
    for _ in range(2):
        exam=start('模拟考试',3)
        app.session(dict(r=exam,op='finish'))
    assert state(3)['mistakes']==0
    http=app.open_server()
    threading.Thread(target=http.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1366,height=890))
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            page.goto(f'http://127.0.0.1:{http.effective_port}/#wrong')
            page.get_by_role('button',name='易错题 · 2').click()
            expect(page.locator('.qrow .red').first).to_have_text('易错 · 已错 3 次')
            expect(page.locator('.qrow .orange').last).to_have_text('易错 · 已错 2 次')
            page.screenshot(path=str(root/'tests/frequent.png'))
            page.get_by_role('button',name='只练易错题 · 2 题').click()
            expect(page.locator('#masteryStatus')).to_contain_text('易错 · 已错 3 次')
            page.locator('[data-mark=master]').click()
            expect(page.locator('#masteryStatus')).to_contain_text('已掌握')
            assert not state(2)['frequent']
            page.locator('[data-mark=master]').click()
            expect(page.locator('#masteryStatus')).to_contain_text('易错 · 已错 3 次')
            assert not errors,errors
            browser.close()
        for i in range(3):
            reset(b_run)
            res=answer(b_run,'正确')
            assert res['frequent']==(i<2)
        assert state()['master'] and state()['focus'] and state()['fav']
        with app.db(True) as c:
            item=app.load(app.get(c,'questions',2)['data'])
            item.update(answer='错误',manual=True)
            app.setq(c,2,item)
        assert not state(2)['frequent'] and state(2)['mistakes']==0 and state(2)['master']
        app.session(dict(r=repeat,op='reset-run'))
        assert not state(2)['attempts']
        with app.db() as c:assert not list(c.execute('pragma foreign_key_check'))
        print('PASS repeated errors, filters, missed exams, history, retries, mastery, regrading and reset')
    finally:
        http.close()
        logging.shutdown()
