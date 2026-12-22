"""Exercise assistant choices with isolated storage and mock HTTP responses."""
import sys,os,tempfile,threading,logging,json
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,LOCALAPPDATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    app.timer=lambda:None
    engine.ENV=Path(tmp)/'.env'
    engine.current=dict(remember=True,connect_timeout=17,read_timeout=143,url=engine.DEFAULT,key='mock-secret',protocol='chat',model='deepseek-flash',vision=True)
    posts=[]
    class Result:
        status_code=200
        def __init__(self,data):self.data=data
        def json(self):return self.data
    def assert_timeout(url,kw):
        if url.startswith('https://alt.invalid/'):assert kw['timeout']==((32,355) if engine.profiles else (10,90))
        if url.startswith('https://api.deepseek.com/'):assert kw['timeout']==(17,143)
    def get(url,**kw):
        assert_timeout(url,kw)
        if url=='https://alt.invalid/v1/models':
            assert kw['headers']['Authorization']=='Bearer alt-secret'
            return Result(dict(data=[dict(id='deepseek-flash'),dict(id='alt-model')]))
        assert url=='https://api.deepseek.com/models'
        assert kw['headers']['Authorization']=='Bearer mock-secret'
        return Result(dict(data=[dict(id=x) for x in ['deepseek-flash','deepseek-v4-pro','another-model']]))
    def post(url,**kw):
        assert_timeout(url,kw)
        data=kw['json']
        if url.startswith('https://alt.invalid/'):
            assert kw['headers']['Authorization']=='Bearer alt-secret'
            posts.append((url,data))
            return Result(dict(choices=[dict(message=dict(content=json.dumps(dict(ok=True,answer='第二接口回答'))))]))
        posts.append((url,data))
        if url.endswith('/tools/search'):
            return Result(dict(results=[dict(url='javascript:alert(1)',title='unsafe'),dict(url='https://example.org/',title='示例网站',summary='测试摘要')]))
        reply=json.dumps(dict(answer='联网解答 [1]' if '测试摘要' in str(data) else '普通回答'),ensure_ascii=False)
        if url.endswith('/responses'):
            return Result(dict(output=[dict(content=[dict(type='output_text',text=reply,annotations=[dict(type='url_citation',title='标题',url='https://example.org/')])])]))
        if url.endswith('/messages'):
            return Result(dict(content=[dict(type='text',text=reply,citations=[dict(type='web_search_result_location',url='https://example.org/',title='标题')])]))
        return Result(dict(choices=[dict(message=dict(content=reply))]))
    engine._post,engine._get=post,get
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1320,height=840))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.set_default_timeout(4200)
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            p.goto(f'http://127.0.0.1:{server.effective_port}/')
            def click(label):p.get_by_role('button',name=label,exact=True).first.click()
            def snap(name):
                if '--screens' in sys.argv:
                    dest=root/'dist'/'1.5.0-controls'
                    dest.mkdir(exist_ok=True)
                    p.locator('#aiDrawer' if name in ['picker','features','effort'] else '#aiComposer').screenshot(path=dest/(name+'.png'))
            click('AI 助手')
            p.evaluate("document.documentElement.dataset.theme='dark'")
            snap('dark')
            def anchored(trigger):
                expect(p.locator('#aiPicker')).to_be_visible()
                expect(p.locator(trigger)).to_have_attribute('aria-expanded','true')
                box=p.locator('#aiPicker').bounding_box()
                drawer=p.locator('#aiDrawer').bounding_box()
                assert not p.locator('#aiPicker').evaluate('e=>e.matches(":modal")')
                assert box['x']>=drawer['x'] and box['x']+box['width']<=drawer['x']+drawer['width']
                assert 0<=p.locator(trigger).bounding_box()['y']-box['y']-box['height']<=10 and box['y']>=0,box
            p.locator('#aiInput').fill('草稿')
            for trigger in ['#aiFeatures','#aiEffort','#aiModel']:
                p.locator(trigger).click()
                anchored(trigger)
            p.keyboard.press('Escape')
            expect(p.locator('#aiDrawer')).to_be_visible()
            expect(p.locator('#aiPicker')).to_be_hidden()
            p.locator('#aiEffort').click()
            snap('effort')
            p.locator('#aiEffort').click()
            expect(p.locator('#aiPicker')).to_be_hidden()
            p.locator('#aiFeatures').click()
            p.locator('#aiFeed').click()
            expect(p.locator('#aiPicker')).to_be_hidden()
            expect(p.locator('#aiInput')).to_have_value('草稿')
            p.locator('#aiModel').click()
            expect(p.locator('.aiModels button')).to_have_count(3)
            snap('picker')
            p.locator('#aiPicker input').fill('pro')
            click('deepseek-v4-pro')
            expect(p.locator('#aiModel')).to_have_text('deepseek-v4-pro')
            p.locator('#aiEffort').click()
            click('高')
            click('可用功能')
            expect(p.locator('#aiPicker')).to_contain_text('未开启或不支持')
            snap('features')
            click('联网搜索 · 关闭')
            p.locator('#aiInput').fill('联网问题')
            p.keyboard.press('Enter')
            expect(p.locator('#aiFeed a')).to_have_count(1)
            expect(p.locator('#aiFeed a')).to_have_attribute('href','https://example.org/')
            assert len(posts)==2 and posts[0][1]['query']=='联网问题'
            data=posts[-1][1]
            assert data['model']=='deepseek-v4-pro' and data['reasoning_effort']=='high'
            assert data['thinking']=={'type':'enabled'}
            assert engine.current['model']=='deepseek-flash' and 'assistant_effort' not in engine.current
            assert 'mock-secret' not in p.content()
            p.locator('#aiInput').fill('再问')
            p.keyboard.press('Enter')
            expect(p.locator('#aiFeed')).to_contain_text('普通回答')
            assert len(posts)==3
            p.set_viewport_size(dict(width=360,height=720))
            p.evaluate("document.documentElement.dataset.theme='light'")
            snap('mobile')
            p.locator('#aiModel').click()
            anchored('#aiModel')
            p.locator('#aiPicker input').fill('custom-manual')
            p.keyboard.press('Enter')
            expect(p.locator('#aiModel')).to_have_text('custom-manual')
            p.locator('#aiEffort').click()
            expect(p.locator('#aiPicker')).to_contain_text('未确认')
            p.keyboard.press('Escape')
            assert p.locator('#aiDrawer').evaluate('e=>e.scrollWidth<=e.clientWidth')
            click('关闭 AI 侧栏')
            p.set_viewport_size(dict(width=1320,height=840))
            click('连接 AI')
            click('添加供应商')
            expect(p.locator('#providerDialog #readTimeout')).to_have_value('90')
            p.locator('#providerName').fill('第二接口')
            p.locator('#serviceUrl').fill('https://alt.invalid/v1')
            p.locator('#keyInput').fill('alt-secret')
            p.locator('#modelId').fill('alt-model')
            click('验证并保存')
            expect(p.locator('#decision')).to_contain_text('alt.invalid')
            p.locator('#decision .primary').click()
            extra=p.locator('.providerRow:not(.inUse)')
            expect(extra).to_contain_text('第二接口')
            other=next(iter(engine.profiles))
            before=len(posts)
            click('设置')
            expect(p.locator('#readTimeout')).to_have_count(0)
            extra.get_by_role('button',name='编辑').click()
            expect(p.locator('#connectTimeout')).to_have_value('10')
            expect(p.locator('#readTimeout')).to_have_value('90')
            p.locator('#connectTimeout').fill('32')
            p.locator('#readTimeout').fill('355')
            click('保存超时设置')
            expect(p.locator('#providerDialog')).to_be_hidden()
            assert len(posts)==before
            p.locator('.providerRow.inUse').get_by_role('button',name='编辑').click()
            expect(p.locator('#readTimeout')).to_have_value('143')
            p.keyboard.press('Escape')
            extra.get_by_role('button',name='编辑').click()
            expect(p.locator('#connectTimeout')).to_have_value('32')
            expect(p.locator('#readTimeout')).to_have_value('355')
            click('验证并保存')
            expect(p.locator('#providerDialog')).to_be_hidden()
            assert engine.current['key']=='mock-secret'
            assert 'alt-secret' not in str(engine.public())+p.content()+engine.ENV.read_text()
            os.environ.pop('PYTHON_DOTENV_DISABLED',None)
            assert engine.read_saved()['profiles'][other]['key']=='alt-secret'
            assert engine.timeouts(engine.read_saved()['profiles'][other])==(32,355)
            os.environ['PYTHON_DOTENV_DISABLED']='1'
            click('首页')
            click('AI 助手')
            p.locator('#aiInput').fill('先问默认模型')
            p.keyboard.press('Enter')
            expect(p.locator('#aiFeed')).to_contain_text('普通回答')
            p.locator('#aiModel').click()
            p.select_option('#aiProvider',other)
            expect(p.locator('.aiModels')).to_contain_text('alt-model')
            snap('picker')
            expect(p.locator('#aiModel')).to_contain_text('第二接口 · alt-model')
            p.locator('#aiInput').fill('再问第二接口')
            p.keyboard.press('Enter')
            expect(p.locator('#aiFeed')).to_contain_text('第二接口回答')
            assert posts[-1][0]=='https://alt.invalid/v1/chat/completions'
            assert posts[-1][1]['model']=='alt-model'
            assert '先问默认模型' not in str(posts[-1])
            assert engine.current['url']==engine.DEFAULT
            click('关闭 AI 侧栏')
            click('连接 AI')
            click('使用')
            expect(p.locator('.providerRow').first).to_contain_text('alt.invalid')
            expect(p.locator('.inUse .providerModel')).to_contain_text('alt-model')
            assert engine.current['key']=='alt-secret'
            assert engine.timeouts(engine.current)==(32,355)
            assert engine.timeouts(engine.public()['profiles'][0])==(17,143)
            click('移除')
            p.locator('#decision .primary').click()
            expect(p.locator('.providerRow')).to_have_count(1)
            assert not engine.profiles
            assert not errors,errors
            browser.close()
        for proto,host,model in [('responses','api.openai.com','gpt-5'),('messages','api.anthropic.com','claude-sonnet-4-6')]:
            engine.current.update(protocol=proto,url='https://'+host+'/v1/'+proto,model=model)
            result=engine.tutor(None,'测试',[],options=dict(model=model,effort='medium',web=True))
            assert result['sources'][0]['url']=='https://example.org/'
            payload=posts[-1][1]
            assert payload['reasoning' if proto=='responses' else 'output_config']['effort']=='medium'
            assert payload['tools']
        before=len(posts)
        try:engine.tutor(None,'测试',[],options=dict(model='abc',effort='max'))
        except engine.CloudError:pass
        else:raise AssertionError('unsupported strength')
        assert len(posts)==before
        print('PASS picker, manual model, effort, one-shot web search, sources and protocol restrictions')
    finally:
        server.close()
        logging.shutdown()
