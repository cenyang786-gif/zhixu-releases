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
    engine.current=dict(url=engine.DEFAULT,key='mock-secret',protocol='chat',model='deepseek-flash',vision=True)
    posts=[]
    class Result:
        status_code=200
        def __init__(self,data):self.data=data
        def json(self):return self.data
    def get(url,**kw):
        assert url=='https://api.deepseek.com/models'
        assert kw['headers']['Authorization']=='Bearer mock-secret'
        return Result(dict(data=[dict(id=x) for x in ['deepseek-flash','deepseek-v4-pro','another-model']]))
    def post(url,**kw):
        data=kw['json']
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
                    p.locator('#aiPicker' if name in ['picker','features'] else '#aiComposer').screenshot(path=dest/(name+'.png'))
            click('AI 助手')
            p.evaluate("document.documentElement.dataset.theme='dark'")
            snap('dark')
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
            p.locator('#aiPicker input').fill('custom-manual')
            p.keyboard.press('Enter')
            expect(p.locator('#aiModel')).to_have_text('custom-manual')
            p.locator('#aiEffort').click()
            expect(p.locator('#aiPicker')).to_contain_text('未确认')
            p.keyboard.press('Escape')
            assert p.locator('#aiDrawer').evaluate('e=>e.scrollWidth<=e.clientWidth')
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
