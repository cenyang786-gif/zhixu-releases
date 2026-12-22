"""Exercise both assistant entries without contacting a model or using the user's bank."""
import json,logging,os,sys,tempfile,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,LOCALAPPDATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    app.timer=lambda:None
    engine.current=dict(model='本地测试',vision=False)
    calls=[]
    def fake(task,content,pictures=()):
        assert task==engine.load_prompt('assistant/tutor')
        data=json.loads(content)
        calls.append(data)
        if data['本次提问']=='重试测试' and calls[-2]['本次提问']!='重试测试':
            raise engine.CloudError('模拟连接失败')
        if len(calls)==21:raise engine.CloudError('模拟重新解析失败')
        if len(calls)==22:
            return dict(answer='正确答案\n【B】鼠标\n解题步骤\n'+('逐步解释。\n'*36))
        return dict(answer='解答 '+str(len(calls))+' <img src=x>')
    engine.ask=fake
    with app.db(True) as c:
        b=app.put(c,'banks',name='测试')
        f=app.put(c,'files',b=b,name='基础.txt',subject='基础',state='已核对',checked=1)
        for i,body in enumerate(['处理器的简称？\nA. CPU\nB. GPU','哪个是输入设备？\nA. 鼠标\nB. 屏幕']):
            q=dict(type=app.TYPES[0],body=body,answer='A',file=f,page=1,num=str(i+1),chapter='',topic='',
                   analysis='原解析',review=False,candidates=[],status='已确认',
                   source=dict(file=f,page=1,answer='A',method='同题标注'))
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        def start(mode):
            return app.newrun(c,dict(b=b,mode=mode,minutes=30,count=2,shuffle_options=True))['r']
        run,exam=start('顺序全量'),start('模拟考试')
    client=app.app.test_client()
    def reject(**params):
        response=client.post('/api/ai-chat',headers={'X-Study':'1'},json=params)
        assert response.status_code==400,response.text
    for r in (run,exam):
        reject(r=r,q=app.session(dict(r=r))['q']['id'])
    reject(message='   ')
    reject(message='a'*4001)
    reject(message='提问',turns=[dict(role='system',content='不应转发')])
    assert not calls
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1366,height=850))
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
            page.goto(f'http://127.0.0.1:{server.effective_port}/#practice/{run}')
            def click(label):page.get_by_role('button',name=label,exact=True).first.click()
            def send(text):
                page.locator('#aiInput').fill(text)
                page.keyboard.press('Enter')
            feed=page.locator('#aiFeed')
            drawer=page.locator('#aiDrawer')
            expect(page.locator('.option')).to_have_count(2)
            expect(page.locator('.aiSolve')).to_have_count(0)
            click('AI 助手')
            expect(drawer).to_be_visible()
            model=drawer.locator('#aiComposer #aiModel')
            expect(model).to_be_visible()
            expect(model).to_have_text(engine.current['model'])
            expect(model.locator('svg.lucide-box')).to_be_visible()
            expect(drawer).not_to_contain_text('Enter 发送')
            expect(drawer.locator('#aiNotice')).not_to_contain_text(engine.current['model'])
            page.locator('#aiInput').fill('第一行')
            page.keyboard.press('Shift+Enter')
            expect(page.locator('#aiInput')).to_have_value('第一行\n')
            expect(feed).to_be_empty()
            expect(page.locator('#aiContext')).to_be_hidden()
            assert not calls
            page.keyboard.press('ArrowRight')
            send('什么是内存？')
            expect(feed).to_contain_text('解答 1')
            assert not calls[0]['题目'] and not calls[0]['之前的问答']
            expect(feed.locator('img')).to_have_count(0)
            page.keyboard.press('Escape')
            expect(drawer).to_be_hidden()
            page.locator('.option').first.click()
            click('提交答案')
            click('AI 解题')
            expect(feed).to_contain_text('解答 2')
            expect(model).to_have_text(engine.current['model'])
            question=calls[1]['题目']
            assert question['当前选项']==['A. GPU','B. CPU'] and question['当前参考答案']=='B'
            assert question['已提交作答']=='A' and not calls[1]['之前的问答']
            send('为什么？')
            expect(feed).to_contain_text('解答 3')
            assert calls[2]['题目']==dict(question,首次解答='解答 2 <img src=x>') and not calls[2]['之前的问答']
            send('重试测试')
            expect(page.locator('#aiStatus')).to_contain_text('模拟连接失败')
            click('重试')
            expect(feed).to_contain_text('解答 5')
            assert calls[3]==calls[4]
            click('关闭 AI 侧栏')
            click('AI 解题')
            expect(feed).to_contain_text('解答 5')
            assert len(calls)==5
            page.keyboard.press('Escape')
            click('AI 助手')
            expect(feed).to_be_empty()
            page.keyboard.press('Escape')
            click('下一题')
            expect(page.locator('.stem')).to_contain_text('输入设备')
            page.set_viewport_size(dict(width=360,height=720))
            page.evaluate("document.documentElement.dataset.theme='dark'")
            click('查看答案')
            click('AI 解题')
            expect(feed).to_contain_text('解答 6')
            assert not calls[-1]['之前的问答'] and '已提交作答' not in calls[-1]['题目']
            assert '输入设备' in calls[-1]['题目']['题干']
            assert drawer.evaluate('el=>el.scrollWidth<=el.clientWidth')
            for i in range(1,15):
                send(f'第{i}轮追问')
                expect(feed.locator('.assistant')).to_have_count(i+1)
            assert [t['question'] for t in calls[-1]['之前的问答']]==[f'第{i}轮追问' for i in range(2,14)]
            assert calls[-1]['题目']['首次解答']=='解答 6 <img src=x>'
            expect(feed).to_contain_text('第1轮追问')
            page.keyboard.press('Escape')
            click('AI 解题')
            expect(feed).to_contain_text('第14轮追问')
            assert feed.evaluate('el=>el.scrollTop')==0
            page.keyboard.press('Escape')
            click('上一题')
            expect(page.locator('.stem')).to_contain_text('处理器')
            click('AI 解题')
            expect(feed).to_contain_text('解答 2')
            expect(feed.locator('.user')).to_have_count(0)
            expect(page.locator('#aiSource')).to_have_text('本地解析')
            page.keyboard.press('Escape')
            click('下一题')
            expect(page.locator('.stem')).to_contain_text('输入设备')
            click('AI 解题')
            expect(feed).to_contain_text('解答 6')
            expect(feed.locator('.user')).to_have_count(0)
            assert len(calls)==20
            click('重新解析')
            page.locator('#decision .primary').click()
            expect(page.locator('#aiStatus')).to_contain_text('模拟重新解析失败')
            expect(feed).to_contain_text('解答 6')
            with app.db() as c:
                saved=app.allrows(c,'select * from ai_explanations order by q')
                assert len(saved)==2 and '解答 6' in saved[1]['data']
                assert all('追问' not in entry['data'] and '为什么' not in entry['data'] for entry in saved)
            click('重试')
            expect(feed.locator('h3').first).to_have_text('正确答案')
            expect(feed).not_to_contain_text('解答 6')
            assert not calls[-1]['之前的问答'] and '首次解答' not in calls[-1]['题目']
            assert feed.evaluate('el=>el.scrollTop===0 && el.scrollHeight>el.clientHeight')
            page.keyboard.press('Escape')
            engine.current=dict(model='provider/long-model-'+'v'*150,vision=False)
            page.reload()
            click('AI 解题')
            expect(model).to_have_text(engine.current['model'])
            expect(model).to_have_attribute('title','当前模型 · '+engine.current['model'])
            expect(page.locator('#aiSource')).to_have_text('本地解析')
            assert len(calls)==22
            page.emulate_media(reduced_motion='reduce')
            page.evaluate("document.documentElement.style.fontSize='32px'")
            for w,h in [(375,720),(812,375)]:
                page.set_viewport_size(dict(width=w,height=h))
                assert drawer.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight<=el.clientHeight')
                assert feed.evaluate('el=>el.scrollWidth<=el.clientWidth && el.clientHeight>80')
                expect(page.locator('#aiInput')).to_be_in_viewport()
                expect(model).to_be_in_viewport()
                expect(page.locator('#aiComposer [type=submit]')).to_be_in_viewport()
                assert model.evaluate("el=>el.getBoundingClientRect().right<=el.nextElementSibling.getBoundingClientRect().left")
                assert page.locator('#aiRefresh').bounding_box()['height']>=44
            page.keyboard.press('Escape')
            engine.current={}
            page.reload()
            click('AI 解题')
            expect(feed).to_contain_text('逐步解释')
            expect(page.locator('#aiSource')).to_have_text('本地解析')
            expect(page.locator('#aiStatus')).to_contain_text('请先连接模型')
            expect(model).to_be_hidden()
            expect(model).to_have_text('')
            expect(page.locator('#aiComposer')).to_be_hidden()
            expect(page.locator('#aiRefresh')).to_be_disabled()
            engine.current=dict(model='本地测试',vision=False)
            with app.db(True) as c:
                qid=saved[1]['q']
                data=app.load(app.get(c,'questions',qid)['data'])
                data['analysis']='更正原解析'
                app.setq(c,qid,data)
            page.reload()
            click('AI 解题')
            expect(page.locator('#aiSource')).to_have_text('原解析已过期')
            expect(feed).to_be_empty()
            assert len(calls)==22
            click('重新解析')
            page.locator('#decision .primary').click()
            expect(feed).to_contain_text('解答 23')
            assert calls[-1]['题目']['原解析']=='更正原解析'
            assert len(calls)==23 and not errors,errors
            browser.close()
        print('PASS assistant: blank, automatic explanation, isolation, shuffle, retry, shortcuts, mobile, offline')
    finally:
        server.close()
        logging.shutdown()

    # Generate once for a submitted answer, then reopen with a new option order.
    first=app.session(dict(r=run,n=0))
    scope=dict(r=run,q=first['q']['id'])
    def explain(task,content,pictures=()):
        question=json.loads(content)['题目']
        calls.append(question)
        return dict(answer='【'+question['当前参考答案']+'】CPU',
                    mistake='你选择了【'+question['已提交作答']+'】GPU')
    engine.ask=explain
    with app.db(True) as c:
        c.execute('delete from ai_explanations where q=?',(scope['q'],))
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(app.ai_chat,[scope,scope]))
    assert len(calls)==24 and sum(r['cached'] for r in results)==1
    assert '错因分析' in results[0]['answer']
    app.session(dict(r=run,n=1))
    reopened=app.session(dict(r=run,n=0))
    assert reopened['q']['display_options']!=first['q']['display_options']
    changed=app.ai_chat(scope)
    assert changed['cached'] and changed['answer']!=results[0]['answer']
    assert changed['answer'].startswith('【'+reopened['q']['display_options'][0][0]+'】CPU')
    app.session(dict(**scope,op='reset-item'))
    app.session(dict(**scope,op='submit',value='A'))
    assert '错因分析' not in app.ai_chat(scope)['answer']
    with app.db(True) as c:
        c.execute('delete from runs where id=?',(exam,))
        archive=app.trash_container(c,b)
        assert not c.execute('select 1 from ai_explanations').fetchone()
        app.restore_deletion(c,app.get(c,'recycle',archive['trashId']))
    engine.current={}
    assert app.ai_chat(scope)['cached'] and len(calls)==24
    print('PASS concurrent opens, remapped labels, changed submission, offline restore from recycle bin')
