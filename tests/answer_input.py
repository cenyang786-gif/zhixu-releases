"""Practice inputs, grading, exam boundaries and simulated speech without a real microphone."""
import ctypes,logging,os,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',LOCALAPPDATA=folder,PORT='0',STUDY_WINDOW='0')
    import app
    app.timer=lambda:None
    app.engine.current={}
    if os.name=='nt':
        with patch.dict(os.environ,STUDY_WINDOW='1'),patch('win32gui.GetForegroundWindow',return_value=123), \
             patch('win32process.GetWindowThreadProcessId',return_value=(1,0)) as owner, \
             patch('win32api.GetAsyncKeyState',return_value=0),patch.object(ctypes.windll.user32,'SendInput',return_value=4) as send:
            assert not app.start_voice_typing()
            send.assert_not_called()
            owner.return_value=(1,os.getppid())
            assert app.start_voice_typing()
            count,keys,size=send.call_args.args
            assert count==4 and size==(40 if ctypes.sizeof(ctypes.c_void_p)==8 else 28)
            assert [(k.data.keyboard.key,k.data.keyboard.flags) for k in keys]==[(91,0),(72,0),(72,2),(91,2)]
    with app.db(True) as c:
        b=app.put(c,'banks',name='输入测试')
        f=app.put(c,'files',b=b,name='练习.txt',path='sample',subject='计算机基础',state='已核对',checked=1)
        for n,(ty,body,ans) in enumerate([
            (0,'中央处理器？\nA. CPU\nB. GPU','A'),
            (1,'输入设备？\nA. 鼠标\nB. 屏幕\nC. 键盘','AC'),
            (2,'鼠标是输入设备。','正确'),
            (5,'举例','鼠标键盘'),
            (5,'举例二','主机'),
            (3,'软件设计分为______和______。','概要设计；详细设计'),
            (3,'CPU 指的是______。','中央处理器'),
            *((t,'文字题'+str(t),'示例') for t in (4,6,7,8,10,11))]):
            q=dict(type=app.TYPES[ty],body=body,answer=ans,num=str(n+1),file=f,page=1,
                   chapter='',topic='',analysis='',review=False,candidates=[],status='已确认',
                   source=dict(file=f,page=1,answer=ans,method='同题标注'))
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        def start(mode,count):
            return app.newrun(c,dict(b=b,mode=mode,minutes=30,count=count,shuffle_options=True))['r']
        run=start('顺序全量',13)
        exam=start('模拟考试',13)
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page()
            p.set_default_timeout(4300)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.on('console',lambda m:print(m.text) if m.type=='error' else None)
            p.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
            p.add_init_script("""window.SpeechRecognition=class {
              start(){window.rec=this;this.onstart()}
              stop(){this.onend()}
              abort(){this.aborted=true}
              emit(s){this.onresult({resultIndex:0,results:[{0:{transcript:s},isFinal:true}]})}
            }""")
            def visit(r):
                p.goto(f'http://127.0.0.1:{server.effective_port}/#practice/{r}')
                p.wait_for_function('r=>current?.run.id===r&&!busy',arg=r)
            def pos(n):
                p.wait_for_function('n=>!busy&&current.run.pos===n',arg=n)
            def correct():
                expect(p.locator('.verdict')).to_have_text('回答正确')
            def retry():
                p.get_by_role('button',name='重做本题').click()
                expect(p.locator('#answers:not(:disabled)')).to_have_count(1)
            press=p.keyboard.press
            visit(run)
            picks=p.locator('.option input')
            p.locator('.option span',has_text='CPU').dblclick()
            correct()
            retry()
            p.locator('.questionNav button').last.focus()
            letter=p.locator('.option span',has_text='CPU').inner_text()[0]
            press(letter.lower())
            expect(p.locator('input[value=A]')).to_be_focused()
            press('Enter')
            correct()
            press('Enter')
            pos(1)
            p.locator('.option',has_text='鼠标').click()
            p.locator('input[value=C]').dblclick()
            correct()
            retry()
            p.locator('.option',has_text='键盘').dblclick()
            correct()
            retry()
            press('1')
            p.keyboard.down('1')
            p.keyboard.down('1')
            p.keyboard.up('1')
            assert p.evaluate('readValue()')=='AC'
            press('Shift+ArrowDown')
            expect(picks.nth(1)).to_be_focused()
            press('Space')
            press('Space')
            press('Enter')
            correct()
            press('Enter')
            pos(2)
            p.locator('.option').first.dblclick()
            correct()
            retry()
            press('f')
            expect(picks.last).to_be_checked()
            press('t')
            expect(picks.first).to_be_focused()
            press('Enter')
            correct()
            press('Enter')
            pos(3)
            field=p.locator('#long')
            mic=p.locator('#voiceButton')
            field.fill('鼠盘')
            field.evaluate('t=>t.setSelectionRange(1,1)')
            mic.click()
            p.evaluate("rec.emit('标键')")
            expect(field).to_have_value('鼠标键盘')
            mic.click()
            expect(mic).to_have_text('语音输入')
            p.evaluate("window.old=rec")
            mic.click()
            p.evaluate("old.emit('过期');rec.onerror({error:'not-allowed'})")
            expect(p.locator('#voiceHint')).to_contain_text('权限')
            mic.click()
            p.evaluate("window.old=rec")
            p.get_by_role('button',name='下一题',exact=True).click()
            pos(4)
            p.evaluate("old.emit('过期')")
            expect(field).to_have_value('')
            assert p.evaluate('old.aborted')
            p.evaluate("window.chrome.webview={}")
            with p.expect_response('**/api/voice-typing') as resp:
                mic.click()
            assert resp.value.json()==dict(opened=False)
            expect(p.locator('#voiceHint')).to_contain_text('Win + H')
            p.get_by_role('button',name='上一题',exact=True).click()
            pos(3)
            expect(field).to_have_value('鼠标键盘')
            press('Control+Enter')
            correct()
            expect(mic).to_have_count(0)
            p.evaluate("delete window.chrome.webview")
            p.evaluate("move('read',5)")
            pos(5)
            blanks=p.locator('.blank')
            expect(blanks).to_have_count(2)
            expect(p.locator('.voiceTarget')).to_have_text('第 1 空')
            assert p.locator('.voiceTarget').evaluate("el=>parseFloat(getComputedStyle(el).fontSize)<=16")
            mic.click()
            p.evaluate("window.old=rec;rec.emit('概要设计')")
            press('Enter')
            expect(blanks.last).to_be_focused()
            expect(p.locator('.voiceTarget')).to_have_text('第 2 空')
            p.evaluate("old.emit('过期')")
            expect(blanks.last).to_have_value('')
            blanks.last.fill('详细')
            mic.click()
            p.evaluate("rec.emit('设计')")
            mic.click()
            expect(blanks.last).to_have_value('详细设计')
            blanks.first.click()
            expect(p.locator('.voiceTarget')).to_have_text('第 1 空')
            blanks.first.select_text()
            mic.click()
            p.evaluate("window.old=rec;rec.emit('概要设计')")
            blanks.last.focus()
            assert p.evaluate('old.aborted')
            expect(blanks.first).to_have_value('概要设计')
            press('Enter')
            correct()
            expect(mic).to_have_count(0)
            retry()
            expect(mic).to_be_visible()
            expect(blanks.last).to_have_value('详细设计')
            p.evaluate("move('read',6)")
            expect(blanks).to_have_count(1)
            mic.click()
            p.evaluate("rec.emit('中央处理器')")
            expect(blanks.first).to_have_value('中央处理器')
            for n in range(7,13):
                p.evaluate("n=>move('read',n)",n)
                pos(n)
                mic.click()
                p.evaluate("rec.emit('正文')")
                expect(field).to_have_value('正文')
            visit(exam)
            ns=p.evaluate('current.nav.length')
            with app.db() as c:
                targets=[n for n,raw in c.execute('select i.n,q.data from items i join questions q on q.id=i.q where i.r=? order by i.n',(exam,)) if app.load(raw)['type'] in app.TYPES[:3]]
                blank_n=next(n for n,raw in c.execute('select i.n,q.data from items i join questions q on q.id=i.q where i.r=?',(exam,)) if app.load(raw)['type']==app.TYPES[3])
            p.evaluate("n=>move('read',n)",blank_n)
            mic.click()
            p.evaluate("rec.emit('考试听写')")
            expect(blanks.first).to_have_value('考试听写')
            expect(p.locator('.feedback')).to_have_count(0)
            for n in targets:
                p.evaluate("n=>move('read',n)",n)
                p.locator('.option').first.dblclick()
                pos(min(n+1,ns-1))
                p.evaluate('saving')
                assert not p.evaluate('current.run.done')
                expect(p.locator('.feedback')).to_have_count(0)
                with app.db() as c:
                    draft,result=c.execute('select draft,result from items where r=? and n=?',(exam,n)).fetchone()
                    assert app.load(draft) and not result
            assert targets and not errors,(targets,errors)
            browser.close()
        print('PASS double click, shuffled keys, focus, multi, exam, retry, simulated dictation across blanks and all text types, native shortcut guards')
    finally:
        server.close()
        logging.shutdown()
