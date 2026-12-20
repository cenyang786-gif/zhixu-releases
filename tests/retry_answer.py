"""Retry should reopen the user's submission, even after completing the run."""
import logging,os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',LOCALAPPDATA=folder,PORT='0')
    import app
    app.timer=lambda:None
    app.engine.current={}
    with app.db(True) as c:
        b=app.put(c,'banks',name='测试')
        f=app.put(c,'files',b=b,name='练习.txt',path='sample',subject='软件工程',state='已核对',checked=1)
        for n,(ty,body,ans) in enumerate([
            (5,'需求获取方法有哪些？','访谈\n问卷'),
            (3,'软件设计分为______和______。','概要设计；详细设计'),
            (0,'哪个阶段明确需求？\nA. 需求分析\nB. 编码','A'),
            (1,'输入设备有哪些？\nA. 键盘\nB. 鼠标\nC. 显示器','AB'),
            (2,'鼠标是输入设备。','正确'),
            (9,'画出流程图','参考图'),
            (10,'写出示例代码。','print(1)')]):
            q=dict(type=app.TYPES[ty],body=body,answer=ans,num=str(n+1),file=f,page=1,
                   chapter='',topic='',analysis='',review=False,candidates=[],status='已确认',
                   source=dict(file=f,page=1,answer=ans,method='同题标注'))
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        r=app.newrun(c,dict(b=b,mode='顺序全量',shuffle_options=True))['r']
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page()
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
            page.goto(f'http://127.0.0.1:{server.effective_port}/#practice/{r}')
            def click(label):
                page.get_by_role('button',name=label,exact=True).click()
                expect(page.locator('#work[inert]')).to_have_count(0)
            def retry():
                click('提交答案')
                click('重做本题')
                expect(page.locator('#answers')).to_be_enabled()
                expect(page.locator('.feedback')).to_have_count(0)
            text=page.locator('#long')
            text.fill('访谈\n问')
            retry()
            expect(text).to_be_focused()
            expect(text).to_have_value('访谈\n问')
            page.keyboard.insert_text('卷')
            click('下一题')
            click('上一题')
            expect(text).to_have_value('访谈\n问卷')
            click('提交答案')
            expect(page.locator('.verdict')).to_have_text('回答正确')
            click('下一题')
            blanks=page.locator('.blank')
            blanks.first.fill('概要设计')
            blanks.last.fill('详')
            retry()
            expect(blanks.first).to_have_value('概要设计')
            expect(blanks.last).to_be_focused()
            page.keyboard.insert_text('细设计')
            click('提交答案')
            expect(page.locator('.verdict')).to_have_text('回答正确')
            for keys in (['B'],['A','C'],['错误']):
                click('下一题')
                for key in keys:page.locator(f'#answers input[value="{key}"]').check()
                order=page.locator('.option').all_text_contents()
                retry()
                assert page.locator('.option').all_text_contents()==order
                assert page.evaluate('readValue()')==''.join(keys)
                click('提交答案')
            click('下一题')
            board=page.locator('#board')
            board.hover()
            page.mouse.down()
            board.hover(position=dict(x=80,y=40))
            page.mouse.up()
            drawing=page.evaluate('readValue()')
            assert drawing
            retry()
            expect(board).to_have_attribute('data-used','1')
            assert page.evaluate('readValue()')==drawing
            click('提交答案')
            click('下一题')
            code='\n  print("<test>")'
            text.fill(code)
            retry()
            expect(text).to_be_focused()
            expect(text).to_have_value(code)
            page.reload()
            expect(text).to_have_value(code)
            assert not errors,errors
            browser.close()
        with app.db() as c:
            prior=[app.load(v) for v, in c.execute('select draft from prior_attempts where r=? order by id',(r,))]
            assert prior==['访谈\n问',['概要设计','详'],'B','AC','错误',drawing,code]
            assert c.execute('select count(*) from attempt_history where r=?',(r,)).fetchone()[0]==13
        reset=app.session(dict(r=r,op='reset-run',n=0))
        assert reset['value'] is None and not any(row['filled'] for row in reset['nav'])
        print('PASS seven retry formats, focus, grading, stable option order, history, reload and full reset')
    finally:
        server.close()
        logging.shutdown()
