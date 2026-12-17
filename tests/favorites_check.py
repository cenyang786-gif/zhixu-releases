import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    engine.current={}
    with app.db(True) as c:
        for label in ['工程','数学']:
            b=app.put(c,'banks',name=label)
            f=app.put(c,'files',b=b,name=label+'.txt',path=label+'.txt',subject=label,state='已核对',checked=1)
            for n in range(15):
                q=dict(file=f,body=label+str(n),page=1,num=str(n),chapter='',topic='',type='判断题',answer='正确',analysis='',source=dict(file=f,page=1),status='已确认',review=False,candidates=[])
                app.put(c,'questions',b=b,f=f,data=app.dump(q),fav=int(n!=0),focus=int(n==0))
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        page.set_default_timeout(4000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/#favorites')
        def click(s):page.get_by_role('button',name=s,exact=True).first.click()
        click('只练收藏 · 28 题')
        expect(page.locator('.stem')).to_have_text('工程1')
        expect(page.locator('.numbers button')).to_have_count(28)
        expect(page.locator('.typeBar')).to_have_count(0)
        click('下一题')
        expect(page.locator('.stem')).to_have_text('工程2')
        click('返回收藏夹')
        page.locator('button.list').first.click()
        expect(page.locator('.stem')).to_have_text('工程2')
        click('返回收藏夹')
        page.select_option('#bk','2')
        expect(page.locator('#favoriteActions')).to_contain_text('14 题')
        page.fill('#search','数学13')
        page.press('#search','Enter')
        expect(page.locator('#favoriteActions')).to_contain_text('1 题')
        click('随机练习')
        expect(page.locator('.stem')).to_have_text('数学13')
        page.locator('input[value="正确"]').check()
        click('提交答案')
        click('再练一轮')
        expect(page.locator('.stem')).to_have_text('数学13')
        expect(page.locator('.numbers button')).to_have_count(1)
        click('标记不会')
        expect(page.get_by_text('已标记不会',exact=True)).to_be_visible()
        page.locator('nav button').filter(has_text='不会的题').click()
        expect(page.locator('.qrow')).to_have_count(3)
        click('只练不会 · 3 题')
        expect(page.locator('.stem')).to_have_text('工程0')
        expect(page.locator('.typeBar')).to_have_count(0)
        page.locator('input[value="错误"]').check()
        click('提交答案')
        click('下一题')
        page.locator('input[value="正确"]').check()
        page.once('dialog',lambda d:d.dismiss())
        click('结束做题')
        expect(page.locator('input[value="正确"]')).to_be_checked()
        page.once('dialog',lambda d:d.accept())
        click('结束做题')
        expect(page.locator('main')).to_contain_text('已提交 1 / 3')
        expect(page.locator('main')).to_contain_text('未提交 2')
        expect(page.locator('main')).to_contain_text('正确率 0%')
        expect(page.locator('input[value="正确"]')).to_be_disabled()
        click('学习记录')
        page.locator('.runEntry .list').filter(has_text='已结束').first.click()
        click('继续本轮')
        expect(page.locator('input[value="正确"]')).to_be_checked()
        click('提交答案')
        click('下一题')
        click('已标记不会')
        expect(page.get_by_text('标记不会',exact=True)).to_be_visible()
        page.locator('input[value="正确"]').check()
        click('提交答案')
        expect(page.locator('main')).to_contain_text('正确率 67%')
        click('再练一轮')
        expect(page.locator('.numbers button')).to_have_count(2)
        click('返回不会的题')
        page.select_option('#bk','2')
        click('随机练习')
        expect(page.locator('.stem')).to_have_text('数学0')
        expect(page.locator('.numbers button')).to_have_count(1)
        click('标记已掌握')
        expect(page.locator('.masteryState')).to_contain_text('已掌握')
        click('首页')
        page.locator('.metrics section').filter(has_text='已掌握').click()
        click('只练已掌握 · 1 题')
        expect(page.locator('.stem')).to_have_text('数学0')
        page.locator('input[value="正确"]').check()
        click('提交答案')
        expect(page.locator('.masteryState')).to_contain_text('已掌握')
        click('再练一轮')
        page.locator('input[value="错误"]').check()
        click('提交答案')
        expect(page.get_by_text('标记已掌握',exact=True)).to_be_visible()
        click('返回已掌握')
        expect(page.locator('.empty')).to_contain_text('还没有已掌握')
        page.locator('nav button').filter(has_text='不会的题').click()
        expect(page.locator('.qrow')).to_have_count(2)
        assert not errors,errors
        browser.close()
    server.close()
    with app.db(True) as c:
        assert not c.execute('select 1 from items join questions on q=questions.id join runs on r=runs.id where fav=0 and mode="收藏题目"').fetchone()
        marked=app.newrun(c,dict(b=0,subject='*',mode='不会的题',ids=[1,2,16,17]))['r']
        assert [row[0] for row in c.execute('select q from items where r=? order by n',(marked,))]==[1,16]
        run=app.newrun(c,dict(b=0,subject='*',mode='收藏题目',ids=[1,2,16,17]))['r']
        assert [row[0] for row in c.execute('select q from items where r=? order by n',(run,))]==[2,17]
    for i in range(3):
        with app.db(True) as c:
            r=app.newrun(c,dict(b=1,mode='单题练习',id=3))['r']
        res=app.session(dict(r=r,op='submit',value='正确'))
        assert res['q']['master']==int(i==2) and res['q']['streak']==i+1
    with app.db(True) as c:
        exam=app.newrun(c,dict(b=1,mode='模拟考试',count=2,minutes=15))['r']
    assert not app.session(dict(r=exam,op='end-practice'))['run']['done']
    assert app.session(dict(r=exam,op='finish'))['run']['done']
    assert app.session(dict(r=exam,op='resume-practice'))['run']['done']
    with app.app.test_client() as client:
        for b in [1,2]:
            res=client.post('/api/reset-bank',json=dict(b=b),headers={'X-Study':'1'})
            assert res.status_code==200
            with app.db() as c:
                assert [row[0] for row in c.execute('select n from items where r=?',(run,))]==([0] if b==1 else [])
        res=client.post('/api/new',json=dict(mode='收藏题目',subject='*',b=0,ids=[1]),headers={'X-Study':'1'})
        assert res.status_code==400
    print('PASS focus, mastery, end/resume, exams and favorites: cross-bank paging, resume, filters, shuffle, repeat, server enforcement and reset')
