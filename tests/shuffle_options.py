"""End-to-end checks for the mapping between screen letters and stored options."""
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
        for n,(ty,body,key) in enumerate([
            (0,'计算机的中央处理器简称是什么？\nＡ．CPU\nＢ．GPU','A'),
            (1,'哪些属于输入设备？\nA. 键盘\nB. 显示器\nC. 鼠标\nD. 音箱','AC'),
            (2,'鼠标是输入设备。','正确'),
            (0,'哪些是存储设备？\nA. 硬盘\nB. U盘\nC. 以上都是','C'),
            (0,'下列哪一种是操作系统？\nA. Python\nB. Word\nC. Linux\nD. Excel','C'),
            (0,'以下哪项正确？\nA. 一\nB. 二\nC. A和B均正确','C'),
        ]):
            q=dict(num=str(n+1),body=body,type=app.TYPES[ty],chapter='',topic='',file=f,page=1,
                   source=dict(file=f,page=1,answer=key,method='同题标注'),answer=key,status='已确认',
                   review=False,analysis='',candidates=[])
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        def start(mode,shuffle=True):
            return app.newrun(c,dict(mode=mode,b=b,subject='计算机基础',minutes=30,count=1,shuffle_options=shuffle))['r']
        normal,memory,exam=start('顺序全量',False),start('背题模式'),start('模拟考试')
    assert 'display_options' not in app.session(dict(r=normal))['q']
    assert app.session(dict(r=exam))['ref'] is None
    assert app.session(dict(r=memory,n=3))['q']['display_options'][-1]==['C','C. 以上都是']
    assert 'display_options' not in app.session(dict(r=memory,n=5))['q']
    app.session(dict(r=memory,n=0))
    http=app.open_server()
    threading.Thread(target=http.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1366,height=850))
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            def visit(run):
                page.goto(f'http://127.0.0.1:{http.effective_port}/#practice/{run}')
                page.wait_for_function('id=>current?.run.id===id&&!busy',arg=run)
            visit(normal)
            page.evaluate("setup(current.run.b,'顺序全量','计算机基础')")
            expect(page.locator('#shuffleOptions')).not_to_be_checked()
            page.locator('#shuffleOptions').check()
            page.locator('#startAction button').click()
            page.wait_for_function('()=>current?.run.shuffle_options===1')
            options=page.locator('#answers .option span')
            expect(options).to_have_text(['A. GPU','B. CPU'])
            page.keyboard.press('b')
            picked=page.locator('#answers .option:has(input:checked) span')
            expect(picked).to_have_text('B. CPU')
            toggle=page.locator('#runShuffleOptions')
            toggle.click()
            expect(picked).to_have_text('Ａ．CPU')
            toggle.click()
            expect(picked).to_have_text('B. CPU')
            page.evaluate("move('read',1)")
            labels=options.all_text_contents()
            assert labels!=['A. 键盘','B. 显示器','C. 鼠标','D. 音箱']
            assert [x[0] for x in labels]==list('ABCD')
            keys=[i for i,t in enumerate(labels) if t[3:] in ('键盘','鼠标')]
            assert len(keys)==2
            for i in reversed(keys):page.keyboard.press(str(i+1))
            page.evaluate("move('read',0)")
            expect(picked).to_have_text('A. CPU')
            page.reload()
            expect(picked).to_have_text('A. CPU')
            page.evaluate("move('reveal')")
            expect(page.locator('.roundAnswer')).to_have_text('A')
            page.evaluate("move('submit')")
            expect(page.locator('.verdict')).to_have_text('回答正确')
            page.evaluate("move('read',1)")
            assert options.all_text_contents()!=labels
            assert {x[3:] for x in picked.all_text_contents()}=={'键盘','鼠标'}
            page.evaluate("reorderRun('shuffle')")
            page.evaluate("reorderRun('sequence')")
            page.evaluate("move('read',1)")
            labels=options.all_text_contents()
            keys=[i for i,t in enumerate(labels) if t[3:] in ('键盘','鼠标')]
            expect(picked).to_have_text([labels[i] for i in keys])
            page.evaluate("move('submit')")
            expect(options).to_have_text(labels)
            expect(page.locator('.verdict')).to_have_text('回答正确')
            expect(page.locator('.roundAnswer')).to_have_text('、'.join(labels[i][0] for i in keys))
            page.locator('#toast').evaluate('el=>el.hidden=true')
            page.screenshot(path=str(root/'tests/shuffle-options.png'))
            page.evaluate("move('read',2)")
            expect(options).to_have_text(['正确','错误'])
            page.evaluate("move('read',4)")
            original=page.evaluate('current.q.id')
            labels=options.all_text_contents()
            page.keyboard.press(next(v[0].lower() for v in labels if v.endswith('Linux')))
            def navigate(key,pos):
                page.keyboard.press(key)
                page.wait_for_function('n=>!busy&&current.run.pos===n',arg=pos)
            for i in range(8):
                navigate('ArrowRight',5)
                expect(options).to_have_text(['A. 一','B. 二','C. A和B均正确'])
                navigate('ArrowLeft',4)
                assert page.evaluate('current.q.id')==original
                last,labels=labels,options.all_text_contents()
                assert labels!=last and {x[3:] for x in labels}=={'Python','Word','Linux','Excel'}
                correct=next(v for v in labels if v.endswith('Linux'))
                expect(picked).to_have_text(correct)
                if i==0:page.evaluate("move('submit')")
                expect(options).to_have_text(labels)
                expect(page.locator('.verdict')).to_have_text('回答正确')
                expect(page.locator('.roundAnswer')).to_have_text(correct[0])
            print('PASS 5 -> 6 -> 5 x8, unique adjacent permutations and stable answer mapping')
            visit(exam)
            expect(toggle).to_have_count(0)
            expect(page.locator('.feedback')).to_have_count(0)
            page.keyboard.press('1')
            page.evaluate("void move('finish')")
            page.locator('#decision .primary').click()
            expect(page.locator('.verdict')).to_have_text('回答错误')
            expect(page.locator('.roundAnswer')).to_have_text('B')
            visit(memory)
            expect(page.locator('.memoryChoices .correctOption')).to_have_text('B. CPU')
            navigate('ArrowRight',1)
            navigate('ArrowLeft',0)
            expect(page.locator('.memoryChoices .correctOption')).to_have_text('A. CPU')
            page.evaluate('openAnswerEditor(true)')
            expect(page.locator('#customAns')).to_have_value('A')
            page.locator('#customAns').fill('B')
            page.get_by_role('button',name='保存答案',exact=True).click()
            expect(page.locator('.memoryChoices .correctOption')).to_have_text('B. GPU')
            expect(page.locator('.roundAnswer')).to_have_text('B')
            assert not errors,errors
            browser.close()
            print('PASS shuffled options: setup, toggle, drafts, reload, keyboard, grading, order, memory, editing, exam')
    finally:
        http.close()
        logging.shutdown()
