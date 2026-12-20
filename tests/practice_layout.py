"""Rearrange live practice controls without changing a draft or exam contents."""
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
        b=app.put(c,'banks',name='期末复习资料')
        f=app.put(c,'files',b=b,name='练习.txt',path='sample',subject='软件工程',state='已核对',checked=1)
        for i,(kind,body,answer) in enumerate([
            ('简答题','常用的需求获取方法有哪些？','访谈、问卷调查、原型法。'),
            ('填空题','软件设计分为______和______。','概要设计；详细设计'),
            ('画图题','画出流程图','参考图'),
            (app.TYPES[0],'哪个阶段明确需求？\nA. 需求分析\nB. 编码','A')]):
            q=dict(type=kind,file=f,page=1,num=str(i+1),chapter='第四章',topic='',body=body,
                   answer=answer,analysis='',status='已确认',review=False,candidates=[],
                   source=dict(file=f,page=1,answer=answer,method='同题标注'))
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        normal,memory,exam=[app.newrun(c,dict(b=b,mode=mode,minutes=30,count=4))['r']
                            for mode in ('顺序全量','背题模式','模拟考试')]
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1366,height=900))
            page.set_default_timeout(4500)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            base=f'http://127.0.0.1:{server.effective_port}/'
            def visit(run):
                page.goto(base+'#practice/'+str(run))
                page.wait_for_function('id=>current?.run.id===id&&!busy',arg=run)
            def click(name):page.get_by_role('button',name=name,exact=True).click()
            def save():
                click('保存布局')
                expect(page.locator('#modal')).to_be_hidden()
            def fits():
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            visit(normal)
            page.evaluate("document.documentElement.dataset.theme='dark'")
            page.fill('#long','保留这份草稿')
            page.evaluate('window.original=document.querySelector("#long")')
            click('自定义布局')
            expect(page.locator('.layoutChips button')).to_have_count(12)
            page.locator('#modal').screenshot(path=str(root/'tests/layout-editor.png'))
            page.locator('[data-key=submit]').drag_to(page.locator('[data-zone="0"] [data-key=next]'),target_position=dict(x=7,y=10))
            expect(page.locator('[data-zone="0"] button')).to_have_text(['上一题','题号','提交答案','下一题'])
            page.locator('[data-key=fav]').click()
            page.select_option('#layoutMove select','3')
            save()
            top=page.locator('[data-slot="0"]')
            expect(top.locator('button')).to_have_text(['上一题','提交答案','下一题'])
            assert page.evaluate('original===document.querySelector("#long") && original.value==="保留这份草稿"')
            click('收藏')
            expect(page.locator('[data-slot="3"] [data-mark=fav]')).to_have_attribute('aria-pressed','true')
            click('查看答案')
            expect(page.locator('.feedback')).to_be_visible()
            expect(top.locator('button')).to_have_text(['上一题','提交答案','下一题'])
            click('下一题')
            expect(page.locator('.blank').first).to_be_focused()
            page.keyboard.insert_text('概要设计')
            page.keyboard.press('Enter')
            page.keyboard.insert_text('详细设计')
            click('提交答案')
            expect(top).to_contain_text('重做本题')
            page.reload()
            expect(top).to_contain_text('重做本题')
            click('下一题')
            page.wait_for_selector('#board')
            page.evaluate('window.original=document.querySelector("#board")')
            page.locator('#board').hover()
            page.mouse.down()
            page.locator('#board').hover(position=dict(x=80,y=45))
            page.mouse.up()
            assert page.evaluate('original.dataset.used')
            click('自定义布局')
            click('翻题靠下')
            click('取消')
            expect(top).to_contain_text('下一题')
            click('自定义布局')
            click('翻题靠下')
            save()
            assert page.evaluate('original===document.querySelector("#board")&&original.dataset.used')
            click('下一题')
            expect(page.locator('[data-slot="3"]')).to_contain_text('修改选项')
            visit(memory)
            click('收起答案')
            click('自定义布局')
            click('常用置顶')
            click('左移')
            save()
            expect(page.locator('#memoryAnswer')).to_be_hidden()
            expect(top).to_contain_text('显示答案')
            click('显示答案')
            expect(page.locator('#memoryAnswer')).to_be_visible()
            visit(exam)
            expect(page.locator('#answers')).to_be_visible()
            expect(top.locator('button')).to_have_text(['上一题','下一题'])
            expect(page.locator('[data-tool=submit],[data-tool=reveal],.feedback')).to_have_count(0)
            page.set_viewport_size(dict(width=390,height=780))
            fits()
            click('自定义布局')
            click('常用置顶')
            save()
            visit(normal)
            page.evaluate("move('read',0)")
            expect(top.locator('button')).to_have_text(['上一题','隐藏答案','提交答案','下一题'])
            fits()
            page.set_viewport_size(dict(width=1366,height=900))
            page.evaluate("document.documentElement.dataset.theme='dark'")
            page.locator('#toast.show').wait_for(state='detached',timeout=6000)
            page.locator('#work').screenshot(path=str(root/'tests/layout-practice.png'),animations='disabled')
            page.goto(base+'#settings')
            click('自定义布局')
            click('恢复默认')
            save()
            visit(normal)
            expect(page.locator('.questionNav')).to_be_visible()
            expect(page.locator('.answerActions')).to_contain_text('提交答案')
            expect(page.locator('#long')).to_have_value('保留这份草稿')
            assert not errors,errors
            browser.close()
        with app.db() as c:
            assert not c.execute('select * from practice_layout').fetchone()
            for layout in ([],[['prev'],[],[],[]],[list(app.LAYOUT_KEYS),['prev'],[],[]]):
                try:app.save_practice_layout(c,layout)
                except ValueError:pass
                else:raise AssertionError(layout)
        print('PASS drag, reorder, presets, reload, draft, drawing, memory, exam, narrow layout, reset')
    finally:
        server.close()
        logging.shutdown()
