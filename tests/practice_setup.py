"""Check independent practice filters, order, mode and saved setup on an isolated bank."""
import logging,os,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,LOCALAPPDATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习')
        f=app.put(c,'files',b=b,name='操作系统.txt',subject='操作系统',state='已核对',checked=1)
        for i in range(1,7):
            q=dict(file=f,num=str(i),body=f'题目 {i}',type='判断题',page=1,chapter='进程管理' if i<5 else '内存管理',
                   topic='调度' if i<5 else '分页',source=dict(file=f,page=1,answer='正确',method='同题标注'),
                   answer='正确',status='已确认',review=False,analysis='',candidates=[])
            if i==4:q.update(status='待核对',answer='',source={},type='简答题')
            app.put(c,'questions',b=b,f=f,data=app.dump(q),fav=int(i in (1,3,4,5)),focus=int(i==3),
                    master=int(i==6),wrong=int(i in (1,2)))
        for i in (1,2,2,5):
            r=app.put(c,'runs',b=b,mode='顺序全量',started=1,deadline=0,subject='操作系统')
            app.put(c,'items',r=r,n=0,q=i,result='{"score":0}',at=1)
        opts=dict(b=b,subject='操作系统',mode='普通练习',scope='全部题目',order='顺序')
        expected={'全部题目':[1,2,3,4,5,6],'未做题目':[3,4,6],'当前错题':[1,2],'历史错题':[1,2,5],
                  '易错题':[2],'收藏题目':[1,3,4,5],'不会的题':[3],'不熟悉':[1,5],'重点复习':[2,3],'已掌握':[6]}
        for scope,ids in expected.items():
            options=dict(opts,scope=scope)
            assert [q['id'] for q in app.practice_scope(c,options)[3]]==ids,scope
            r=app.newrun(c,options)['r']
            assert [q for q, in c.execute('select q from items where r=? order by n',(r,))]==ids,scope
        with patch.object(app.random,'shuffle',lambda rows:rows.reverse()):
            exam=app.newrun(c,dict(opts,mode='模拟考试',scope='收藏题目',chapter='进程管理',order='乱序',count='2',minutes='15'))['r']
            assert [q for q, in c.execute('select q from items where r=? order by n',(exam,))]==[4,3]
        assert app.run_history(c)[0]['practice_setup']['order']=='乱序'
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1280,height=900),reduced_motion='reduce')
            p.set_default_timeout(4500)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            p.goto(f'http://127.0.0.1:{server.effective_port}/#bank/{b}')
            p.locator('header').get_by_role('button',name='开始练习').click()
            dialog=p.locator('#modal')
            def choose(label):dialog.get_by_role('radio',name=label,exact=True).check()
            def snap(name):
                if '--screens' in sys.argv:dialog.screenshot(path=Path(sys.argv[-1])/(name+'.png'))
            info=dialog.locator('#rangeInfo')
            expect(info).to_contain_text('符合条件：6 / 6')
            expect(dialog.locator('#practiceScope option')).to_have_count(10)
            expect(dialog.get_by_role('radio',name='顺序')).to_be_checked()
            snap('practice')
            p.select_option('#practiceScope','收藏题目')
            p.select_option('#ch','进程管理')
            expect(info).to_contain_text('3 / 4')
            dialog.get_by_role('radio',name='顺序').press('ArrowRight')
            expect(dialog.get_by_role('radio',name='乱序')).to_be_checked()
            choose('背题模式')
            expect(info).to_contain_text('可背 2 / 3')
            choose('智能复习')
            expect(dialog.locator('#manualRange')).to_be_hidden()
            expect(info).to_contain_text('待复习 3 题')
            choose('模拟考试')
            expect(dialog.get_by_role('radio',name='乱序')).to_be_checked()
            expect(info).to_contain_text('3 / 4')
            p.fill('#amount','4')
            dialog.get_by_role('button',name='开始考试').click()
            assert p.locator('#amount').evaluate('e=>e.validity.rangeOverflow')
            p.fill('#amount','2')
            choose('顺序')
            for w,h in [(1280,900),(768,1024),(375,812),(320,640),(844,375)]:
                p.set_viewport_size(dict(width=w,height=h))
                for theme in ('dark','light'):
                    p.evaluate('t=>document.documentElement.dataset.theme=t',theme)
                    assert dialog.evaluate("""d=>[d,d.querySelector('#practiceSetup'),d.querySelector('.rangeFooter')]
                        .every(e=>e.scrollWidth<=e.clientWidth+1)&&d.scrollHeight<=d.clientHeight+1"""),(w,h,theme)
                    assert p.locator('#startAction button').is_visible()
                    if theme=='dark' and w in (1280,375):snap(f'exam-{w}')
            choose('普通练习')
            expect(dialog.get_by_role('radio',name='乱序')).to_be_checked()
            expect(p.locator('#examFields')).to_be_hidden()
            choose('顺序')
            dialog.get_by_role('button',name='开始练习').click()
            expect(p.locator('.numbers button')).to_have_count(3)
            expect(p.locator('.typePill.selected')).to_have_text('全部题型 3')
            p.locator('.typePill[value=判断题]').click()
            expect(p.locator('.numbers button')).to_have_count(2)
            expect(p.locator('.typePill.selected')).to_have_text('判断题 2')
            p.locator('.typePill').first.click()
            expect(p.locator('.numbers button')).to_have_count(3)
            p.reload()
            p.get_by_role('button',name='切换模式').click()
            expect(p.locator('#practiceScope')).to_have_value('收藏题目')
            expect(p.locator('#ch')).to_have_value('进程管理')
            expect(info).to_contain_text('3 / 4')
            dialog.get_by_role('button',name='取消').click()
            expect(dialog).to_be_hidden()
            assert not errors,errors
            browser.close()
        print('PASS practice modes, scopes, order, memory answers, exam limits, persistence and layout')
    finally:
        server.close()
        logging.shutdown()
