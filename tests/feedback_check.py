"""Check verdicts in the real practice UI with disposable questions and no cloud calls."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app
    app.timer=lambda:None
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习资料')
        f=app.put(c,'files',b=b,name='软件工程.txt',path='软件工程.txt',subject='软件工程',state='已核对',checked=1)
        for i,(ty,body,answer) in enumerate([
            (app.TYPES[0],'哪个阶段确定系统需要实现的功能？\nA. 需求分析\nB. 编码','A'),
            ('判断题','测试可以证明程序不存在缺陷。','错误'),
            ('填空题','软件设计分为______和______。','概要设计；详细设计'),
            ('简答题','什么是软件工程？','')
        ]):
            src=dict(file=f,page=1,method='同题标注',answer=answer) if answer else None
            q=dict(type=ty,body=body,answer=answer,source=src,file=f,page=1,num=str(i+1),topic='',chapter='',
                   analysis='需求分析明确系统应实现的功能。' if not i else '',candidates=[],review=False,
                   status='已确认' if answer else '暂无标准答案')
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        run=app.newrun(c,dict(b=b,mode='顺序全量',subject='软件工程'))['r']
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport={'width':1280,'height':860})
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False,version='1.3.11')))
            page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>window.copied=t}})")
            page.goto('http://127.0.0.1:'+str(server.effective_port)+'/#practice/'+str(run))
            def click(name):page.get_by_role('button',name=name,exact=True).first.click()
            page.wait_for_selector('.questionNav')
            assert page.locator('.questionNav').evaluate("el=>el.getBoundingClientRect().bottom < document.querySelector('.stem').getBoundingClientRect().top")
            expect(page.get_by_role('button',name='上一题',exact=True)).to_be_disabled()
            def check(state,title,icon):
                box=page.locator('.feedback.'+state)
                expect(box.locator('.verdict')).to_have_text(title)
                expect(box.locator('.verdict svg.lucide-'+icon)).to_be_visible()
                expect(box.locator('.verdict')).to_be_in_viewport()
                text=box.inner_text()
                assert not any(s in text for s in [' 分','计分','估分','得分','评分']),text
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                box.screenshot(path=str(root/'tests'/('feedback-'+state+'.png')))
            click('查看答案')
            expect(page.locator('.feedback pre').first).to_have_text('A')
            click('复制答案')
            expect(page.locator('.copyAnswer .lucide-check')).to_be_visible()
            assert page.evaluate('window.copied')=='A'
            expect(page.locator('.verdict')).to_have_count(0)
            click('隐藏答案')
            expect(page.locator('.copyAnswer')).to_have_count(0)
            page.locator('input[value="A"]').check()
            click('提交答案')
            check('good','回答正确','check')
            expect(page.locator('.feedback')).to_contain_text('需求分析明确')
            click('下一题')
            expect(page.locator('input[value="正确"]')).to_be_focused()
            expect(page.locator('#answers :checked')).to_have_count(0)
            page.evaluate("document.documentElement.dataset.theme='dark'")
            page.locator('input[value="正确"]').check()
            click('提交答案')
            check('bad','回答错误','x')
            expect(page.locator('.feedback pre').first).to_have_text('错误')
            click('下一题')
            page.set_viewport_size({'width':390,'height':780})
            expect(page.locator('.blank').first).to_be_focused()
            page.keyboard.insert_text('概要设计')
            click('下一题')
            expect(page.locator('#long')).to_be_focused()
            page.keyboard.insert_text('测试内容')
            click('上一题')
            expect(page.locator('.blank').last).to_be_focused()
            expect(page.locator('.blank').first).to_have_value('概要设计')
            page.keyboard.insert_text('测试')
            click('提交答案')
            check('partial','部分正确','minus')
            page.evaluate("""()=>{
                navigator.clipboard.writeText=async()=>{throw new Error('denied')}
                document.execCommand=command=>{window.fallback=String(getSelection());return command==='copy'}
            }""")
            click('复制答案')
            expect(page.locator('.copyAnswer .lucide-check')).to_be_visible()
            assert page.evaluate('window.fallback')=='概要设计；详细设计'
            expect(page.locator('.feedback .tag')).to_have_text(['第 1 空 ✓','第 2 空 ×'])
            click('下一题')
            expect(page.locator('#long')).to_be_focused()
            expect(page.locator('#long')).to_have_value('测试内容')
            click('提交答案')
            check('pendingResult','暂未判定','circle-help')
            page.set_viewport_size({'width':1280,'height':860})
            click('学习记录')
            expect(page.locator('h1')).to_have_text('学习记录')
            expect(page.locator('main')).to_contain_text('部分正确')
            expect(page.locator('main')).not_to_contain_text('得分')
            assert not errors,errors
            browser.close()
        with app.db() as c:
            assert [r[0] for r in c.execute("select json_extract(result,'$.score') from items order by n")]==[100,0,50,None]
        print('PASS verdicts, icons, light/dark, mobile, answer preview, history and statistics')
    finally:
        server.close()
