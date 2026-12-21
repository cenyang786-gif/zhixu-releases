"""Test saved shortcuts, conflicts and the inline feedback using an isolated bank."""
import logging,os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as db:
    os.environ.update(STUDY_DATA=db,LOCALAPPDATA=db,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app
    app.timer=lambda:None
    app.engine.current={}
    with app.db(True) as c:
        b=app.put(c,'banks',name='输入测试')
        f=app.put(c,'files',b=b,name='练习.txt',path='sample',subject='计算机基础',state='已核对',checked=1)
        for n,(ty,body,ans) in enumerate([
            (0,'中央处理器的简称是？\nA. CPU\nB. GPU','A'),
            (1,'下面哪些属于输入设备？\nA. 鼠标\nB. 屏幕\nC. 键盘\nD. 耳机','AC'),
            (2,'鼠标是输入设备。','√'),
            (5,'请列举常用输入设备。','鼠标和键盘'),
            (0,'未提供答案\nA. 测试\nB. 示例','')]):
            q=dict(type=app.TYPES[ty],body=body,answer=ans,num=str(n+1),file=f,page=1,
                   chapter='',topic='',analysis='',review=False,candidates=[],status='已确认' if ans else '暂无标准答案',
                   source=dict(file=f,page=1,answer=ans,method='同题标注'))
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        def start(mode):
            return app.newrun(c,dict(b=b,mode=mode,minutes=30,count=5,shuffle_options=True))['r']
        run=start('顺序全量')
        exam=start('模拟考试')
        memory=start('背题模式')
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport={'width':1320,'height':900})
            p.set_default_timeout(4400)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
            def visit(r):
                p.goto(f'http://127.0.0.1:{server.effective_port}/#practice/{r}')
                p.wait_for_function('r=>current?.run.id===r&&!busy',arg=r)
                expect(p.locator('#work')).to_be_visible()
            def pos(n):
                p.wait_for_function('n=>!busy&&current.run.pos===n',arg=n)
            def click(label):
                p.get_by_role('button',name=label,exact=True).first.click()
            def bind(name,key):
                p.locator('[data-bind="'+name+'"]').click()
                press(key)
            def snap(name):
                if '--screens' in sys.argv:
                    p.wait_for_timeout(550)
                    p.screenshot(path='tmp/keys-'+name+'.png')
            press=p.keyboard.press
            visit(run)
            press('1')
            click('快捷键设置')
            bind('next','ArrowLeft')
            expect(p.locator('#keyMessage')).to_contain_text('上一题')
            expect(p.locator('#shortcutEditor .primary')).to_be_disabled()
            press('a')
            expect(p.locator('#keyMessage')).to_contain_text('选项 A')
            snap('conflict')
            press('Control+c')
            expect(p.locator('#keyMessage')).to_contain_text('系统')
            press('k')
            bind('submit','q')
            bind('reveal','Shift+v')
            bind('text','Control+Shift+Enter')
            bind('choiceA','z')
            click('保存快捷键')
            expect(p.locator('#modal')).not_to_be_visible()
            expect(p.locator('.option input').first).to_be_checked()
            expect(p.locator('#practiceHints .pickHint')).to_contain_text('Q')
            expect(p.locator('#answers .pickHint')).to_have_count(0)
            assert p.evaluate("$('#practiceHints').getBoundingClientRect().top>=$('#answers').getBoundingClientRect().bottom")
            press('ArrowRight')
            pos(0)
            press('k')
            pos(1)
            p.reload()
            expect(p.locator('.pickHint')).to_contain_text('Z')
            press('Shift+v')
            expect(p.locator('.feedback')).to_be_visible()
            press('Shift+v')
            expect(p.locator('.feedback')).to_have_count(0)
            press('z')
            expect(p.locator('.option input').first).to_be_checked()
            press('z')
            p.locator('input[value=A]').check()
            p.locator('input[value=B]').check()
            labels=p.locator('.option span').all_text_contents()
            correct='、'.join(t[0] for t in labels if t.endswith(('键盘','鼠标')))
            p.evaluate("document.documentElement.dataset.theme='dark'")
            press('q')
            expect(p.locator('.feedback .rightChoice b')).to_have_text(correct)
            expect(p.locator('.option[data-grade=wrong]')).to_contain_text('屏幕')
            expect(p.locator('.option[data-grade=miss]')).to_contain_text('键盘')
            expect(p.locator('.option[data-grade=hit]')).to_contain_text('鼠标')
            expect(p.locator('#answerFlash')).to_have_count(0)
            expect(p.locator('.feedback.bad .pickCompare')).to_be_visible()
            expect(p.locator('.feedback.bad .pickCompare>div')).to_have_count(2)
            expect(p.locator('.option[data-grade=miss]')).to_have_attribute('data-marking','漏选')
            assert p.locator('.feedback.bad .verdict svg path').count()==2
            assert p.locator('#work').evaluate("el=>el.getAnimations({subtree:true}).every(a=>!a.animationName||a.animationName==='drawCross')")
            snap('wrong')
            press('r')
            expect(p.locator('#answerFlash')).to_have_count(0)
            p.locator('input[value=B]').uncheck()
            p.locator('input[value=C]').check()
            press('q')
            expect(p.locator('.feedback.good .verdict')).to_be_visible()
            expect(p.locator('#answerFlash')).to_have_count(0)
            assert p.locator('.verdict').evaluate("el=>el.getAnimations({subtree:true}).some(a=>a.animationName==='confetti')")
            snap('good')
            expect(p.locator('.victoryBurst')).to_have_count(0)
            p.reload()
            expect(p.locator('.feedback.good')).to_be_visible()
            expect(p.locator('.victoryBurst,.justGraded')).to_have_count(0)
            press('q')
            pos(2)
            p.set_viewport_size({'width':390,'height':800})
            p.emulate_media(reduced_motion='reduce')
            press('f')
            press('q')
            expect(p.locator('.feedback .rightChoice b')).to_have_text('正确')
            assert p.locator('.feedback').evaluate('el=>el.getAnimations({subtree:true}).length')==0
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            snap('mobile')
            press('Escape')
            expect(p.locator('#answerFlash')).to_have_count(0)
            press('q')
            pos(3)
            p.locator('#long').focus()
            p.keyboard.type('ksjq')
            expect(p.locator('#long')).to_have_value('ksjq')
            p.locator('#long').fill('鼠标和键盘')
            press('Control+Shift+Enter')
            expect(p.locator('.feedback.good')).to_be_visible()
            press('k')
            pos(4)
            press('2')
            press('q')
            expect(p.locator('.pendingResult')).to_be_visible()
            expect(p.locator('#answerFlash,.option[data-grade]')).to_have_count(0)
            p.set_viewport_size({'width':1320,'height':900})
            visit(memory)
            press('k')
            pos(1)
            press('Shift+v')
            expect(p.locator('#memoryToggle')).to_have_attribute('aria-expanded','false')
            visit(exam)
            press('Shift+v')
            expect(p.locator('.feedback,#answerFlash,.option[data-grade]')).to_have_count(0)
            p.evaluate("go('settings')")
            click('快捷键设置')
            click('恢复默认')
            click('保存快捷键')
            expect(p.locator('#modal')).not_to_be_visible()
            visit(run)
            assert p.evaluate("S.shortcuts.next==='ArrowRight'&&S.shortcuts.submit==='Enter'")
            assert not errors,errors
            browser.close()
        print('PASS conflicts, saved/reset keys, shuffled wrong/missed choices, retry, text, judgment, pending, memory, exam, reduced motion')
    finally:
        server.close()
        logging.shutdown()
