import os,sys,tempfile,threading,logging
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,LOCALAPPDATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    app.timer=lambda:None
    with app.db(True) as c:
        for label in ['工程','数学']:
            b=app.put(c,'banks',name=label)
            f=app.put(c,'files',b=b,name=label+'.txt',path=label+'.txt',subject=label,state='已核对',checked=1)
            for n in range(30):
                q=dict(file=f,body=label+str(n),page=1,num=str(n),chapter='',topic='',type='判断题' if n%2 else '简答题',answer='正确',analysis='',source=dict(file=f,page=1),status='已确认',review=n==29,candidates=[])
                app.put(c,'questions',b=b,f=f,data=app.dump(q),fav=int(n<2),focus=int(n<28),wrong=int(n==0),master=int(n==28))
        regular=app.newrun(c,dict(b=b,mode='顺序全量'))['r']
        for _ in range(2):
            r=app.newrun(c,dict(b=b,mode='顺序全量'))['r']
            c.execute('update items set at=10,result=? where r=? and n=0',(app.dump(dict(score=0)),r))
        exam=app.newrun(c,dict(b=b,mode='模拟考试',count=2,minutes=30))['r']
        try:app.newrun(c,dict(mode=app.MEMORY_MODE,memory_source='record',previous=exam))
        except ValueError:pass
        else:raise AssertionError('live exam')
        forged=dict(mode=app.MEMORY_MODE,memory_source='favorites',ids=[1,1,3,30,31])
        assert [q['id'] for q in app.practice_scope(c,forged)[3]]==[1,31]
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page()
            p.set_default_timeout(4500)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            url=f'http://127.0.0.1:{server.effective_port}/#'
            def click(label):p.get_by_role('button',name=label,exact=True).first.click()
            for src,count in [('focus',28),('favorites',4),('all',58),('wrong',2),('master',2),('frequent',1),('history',1),('record',29)]:
                dest='history' if src=='record' else src
                p.goto(url+dest)
                p.wait_for_selector('#main h1')
                if src=='focus':p.select_option('#subjectFilter','工程')
                if src=='record':
                    expect(p.locator(f'.runEntry:has(input[value="{exam}"]) .runMemory')).to_have_count(0)
                    p.locator(f'.runEntry:has(input[value="{regular}"]) .runMemory').click()
                else:click('背题模式')
                expect(p.locator('#modal')).to_contain_text(f'可背 {count} /')
                click('开始背题')
                expect(p.locator('#memoryAnswer')).to_be_visible()
                expect(p.locator('.numbers button')).to_have_count(count)
                assert p.evaluate('current.run.memory_source')==src
                if src=='focus':
                    p.locator('.typePill[value="判断题"]').click()
                    expect(p.locator('.numbers button')).to_have_count(14)
                    p.reload()
                    expect(p.locator('.numbers button')).to_have_count(14)
                    expect(p.locator('.stem')).to_contain_text('工程')
                p.locator('button[onclick="leave()"]').click()
                p.wait_for_url(url+dest)
                p.wait_for_selector('.runEntry' if dest=='history' else '#questions')
                if src=='focus':expect(p.locator('#subjectFilter')).to_have_value('工程')
            assert not errors,errors
            with app.db() as c:assert c.execute('select count(*) from attempt_history').fetchone()[0]==2
            browser.close()
            print('PASS list memory, exam guard, filters, cross-bank, pagination, history and score isolation')
    finally:
        server.close()
        logging.shutdown()
