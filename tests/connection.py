"""Offline protocol and privacy checks. No requests leave this process."""
import os,tempfile,sys,json,secrets,threading,io,logging
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
work=tempfile.TemporaryDirectory()
base=Path(work.name)
os.environ['STUDY_DATA']=str(base/'testdata')
os.environ['LOCALAPPDATA']=str(base)
os.environ['PYTHON_DOTENV_DISABLED']='1'
for key in ['STUDY_AI_DPAPI','AI_KEY','DEEPSEEK_API_KEY']:os.environ.pop(key,None)
import engine
engine.ENV=base/'.env'
os.environ.pop('PYTHON_DOTENV_DISABLED',None)
engine.current={}
import app
client=app.app.test_client()
headers={'X-Study':'1'}
token='test-'+secrets.token_hex(20)
with patch.dict(os.environ,{'AI_KEY':token,'DEEPSEEK_API_KEY':token}):
    assert not engine.startup()
    engine.ENV.write_text('AI_KEY='+token+'\nDEEPSEEK_API_KEY='+token+'\n')
    assert not engine.startup()
    engine.ENV.unlink()
class Response:
    def __init__(self,obj,status=200):self.obj=obj;self.status_code=status
    def json(self):return self.obj
calls=[]
timeouts=[]
def service(url,**opts):
    assert opts['allow_redirects']==False
    assert url.startswith('https://')
    p=opts['json']
    h=opts['headers']
    calls.append(url)
    timeouts.append(opts['timeout'])
    if p['model']=='unauthorized':return Response({},401)
    if p['model']=='redirect':return Response({},302)
    if p['model']=='invalid':return Response({})
    data=json.dumps(p,ensure_ascii=False)
    answer={'ok':True}
    if '逐行转录' in data:
        assert 'base64' in data
        answer={'text':'判断题\n1. 测试描述。\n答案：正确'}
    if '逐字原文' not in data and '起始行号' in data:answer={'questions':[[2,'判断题','测试',3]]}
    if '候选与本题' in data:answer={'编号':1,'题型':'判断题','知识点':'测试'}
    if '原有评分' in data:answer={'可靠':True,'覆盖度':60,'命中':['测试'],'遗漏':[],'错误':[]}
    s=json.dumps(answer,ensure_ascii=False)
    if url.endswith('/messages'):
        assert h['x-api-key']==token
        return Response({'content':[dict(type='text',text=s)]})
    assert h['Authorization']=='Bearer '+token
    if url.endswith('/responses'):return Response({'output':[{'content':[dict(type='output_text',text=s)]}]})
    assert url.endswith('/chat/completions')
    return Response({'choices':[{'message':{'content':s}}]})

def connection(**kw):
    data={'action':'test','protocol':'chat','key':token,'model':'deepseek-flash','url':'https://api.deepseek.com','remember':True,'vision':True}
    data.update(kw)
    resp=client.post('/api/connection',headers=headers,json=data)
    assert token not in resp.text
    return resp

def set_timeouts(**kw):
    return client.post('/api/ai-timeouts',headers=headers,json=kw)

def saved_timeouts():
    conn=client.post('/api/state',headers=headers,json={}).json['connection']
    return {k:conn[k] for k in ('connect_timeout','read_timeout')}

with patch.object(engine.requests,'post',service),patch.object(engine.requests,'get',return_value=Response({'data':[{'id':'deepseek-flash'}]})) as models:
    assert client.post('/api/connection',headers={'Origin':'https://elsewhere.invalid',**headers},json={}).status_code==403
    assert engine.timeouts(saved_timeouts())==(10,90)
    custom=dict(connect_timeout=23,read_timeout=240)
    assert set_timeouts(**custom).status_code==200 and saved_timeouts()==custom
    assert not calls and not models.called and not engine.current
    for proto in ('chat','messages','responses'):
        assert connection(protocol=proto,url='https://test.invalid/v1').status_code==200
        assert timeouts[-1]==(23,240)
    assert not engine.current
    assert connection(action='models').status_code==200
    assert models.call_args.kwargs['timeout']==(23,240)
    size=len(calls)
    for field,limit in [('connect_timeout',120),('read_timeout',600)]:
        for value in [None,True,0,-1,1.5,'30',limit+1]:
            assert set_timeouts(**{**custom,field:value}).status_code==400
    assert set_timeouts(read_timeout=15).status_code==400
    assert set_timeouts(provider='removed',**custom).status_code==400
    assert connection(action='save',connect_timeout=10,read_timeout=90).status_code==400
    assert saved_timeouts()==custom
    assert len(calls)==size and models.call_count==1
    assert engine.load_connections()==({},{},(23,240))
    assert connection(action='save').status_code==200
    assert timeouts[-1]==(23,240)
    assert engine.timeouts(engine.startup())==(23,240)
    legacy=engine.current.copy()
    for key in custom:legacy.pop(key)
    with patch.object(engine,'current',legacy):
        assert engine.timeouts(engine.public())==(10,90)
        assert engine.ask('test','test')['ok'] and timeouts[-1]==(10,90)
    size=len(calls)
    original=engine.startup()
    status=engine.condition
    assert set_timeouts(connect_timeout=1,read_timeout=600).status_code==200
    assert engine.startup()==dict(original,connect_timeout=1,read_timeout=600)
    assert engine.condition==status and len(calls)==size
    assert connection(key='').status_code==200 and timeouts[-1]==(1,600)
    assert set_timeouts(**custom).status_code==200
    engine.current,engine.profiles,engine.idle_timeout=engine.load_connections()
    assert saved_timeouts()==custom
    for exc,message in [(engine.requests.ConnectTimeout(),'连接超时（23 秒）'),
                        (engine.requests.ReadTimeout(),'读取超时（240 秒）'),
                        (engine.requests.ConnectionError(engine.ReadTimeoutError(None,'/','test')),'读取超时（240 秒）')]:
        with patch.object(engine,'_post',side_effect=exc):
            resp=connection()
            assert resp.status_code==400 and message in resp.json['error']
    assert token not in engine.ENV.read_text() and token not in client.post('/api/state',headers=headers,json={}).text
    assert engine.startup()['key']==token
    from dotenv import dotenv_values
    encrypted=dotenv_values(engine.ENV)['STUDY_AI_DPAPI']
    with patch.dict(os.environ,{'STUDY_AI_DPAPI':encrypted}):
        with patch.object(engine,'ENV',base/'other.env'):
            assert not engine.startup()
            engine.ENV.write_text('STUDY_AI_DPAPI=${STUDY_AI_DPAPI}\n')
            assert not engine.startup()
    assert connection(key='').status_code==200
    size=len(calls)
    for invalid in ['http://test.invalid','https://malicious.invalid','https://a:b@x.invalid','https://test.invalid?api_key=oops','https://api.deepseek.com/other']:
        assert connection(url=invalid,key='').status_code==400
    assert len(calls)==size
    for model in ('unauthorized','redirect','invalid'):
        assert connection(action='save',model=model).status_code==400
    assert engine.public()['model']=='deepseek-flash'
    assert saved_timeouts()==custom
    size=len(timeouts)
    assert engine.ocr(Image.new('RGB',(50,50))).endswith('正确')
    assert engine.locate(['判断题','1. 测试描述。','答案：正确'])[1][0]=='判断题'
    q=dict(body='测试描述',type='判断题',candidates=[dict(answer='正确',method='原文')],answer='正确',analysis='')
    assert engine.suggest(q)['candidate']==0
    assert engine.critique(q,'测试')['score']==60
    assert timeouts[size:]==[(23,240)]*4
    assert connection(action='save',remember=False).status_code==200
    assert engine.current['key']==token and not engine.startup()
    assert set_timeouts(**custom).status_code==200
    assert engine.load_connections()==({},{},(23,240))
    assert connection(action='disconnect').status_code==200
    assert not engine.current and not engine.startup()
    assert saved_timeouts()==custom
    assert set_timeouts(connect_timeout=10,read_timeout=90).status_code==200
    print("Timeouts, DPAPI, session-only, disconnect, HTTPS, key scope, redirect, redaction, cloud formats, OCR, grading OK")
    srv=make_server('127.0.0.1',0,app.app,threaded=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        br=pw.chromium.launch(channel="chrome",headless=True)
        tab=br.new_page(viewport={'width':1270,'height':827})
        errors=[]
        tab.on('pageerror',lambda e:errors.append(str(e)))
        tab.route('**/api/update',lambda route:route.fulfill(json=dict(repo='',pending=False)))
        tab.set_default_timeout(4000)
        tab.goto('http://127.0.0.1:'+str(srv.server_port)+'/#settings')
        connect=tab.locator('#connectTimeout')
        read=tab.locator('#readTimeout')
        add=tab.get_by_role('button',name='添加供应商')
        edit=tab.locator('.inUse').get_by_role('button',name='编辑')
        dialog=tab.locator('#providerDialog')
        providers=tab.locator('.providerList')
        assert not connect.count()
        add.click()
        assert (connect.input_value(),read.input_value())==('10','90')
        save=tab.get_by_role('button',name='保存超时设置')
        assert tab.locator('#editorTitle').inner_text()=='添加供应商'
        connect.fill('23')
        read.fill('601')
        size=len(calls)
        save.click()
        assert read.evaluate('el=>!el.validity.valid') and engine.timeouts(saved_timeouts())==(10,90)
        read.fill('240')
        tab.evaluate('render(true)')
        assert read.evaluate('el=>document.activeElement===el') and read.input_value()=='240'
        save.click()
        dialog.wait_for(state='hidden')
        assert len(calls)==size and saved_timeouts()==custom
        tab.reload()
        add.click()
        assert (connect.input_value(),read.input_value())==('23','240')
        tab.locator('#providerName').fill('常用接口')
        connect.fill('24')
        assert tab.locator('#keyInput').get_attribute('type')=='password'
        tab.locator('#keyInput').fill(token)
        tab.get_by_text('获取可用模型',exact=True).click()
        tab.locator('#modelPicker .aiOption').click()
        assert models.call_args.kwargs['timeout']==(24,240)
        tab.get_by_text('测试连接',exact=True).click()
        tab.wait_for_selector('text=测试成功')
        assert timeouts[-1]==(24,240) and not engine.current
        tab.get_by_text('验证并保存',exact=True).click()
        tab.wait_for_selector('.inUse .providerName b:text-is("常用接口")')
        assert engine.timeouts(saved_timeouts())==(24,240)
        assert not tab.locator('#keyInput').count()
        assert token not in tab.content()
        assert not tab.evaluate("Object.keys(localStorage).length+Object.keys(sessionStorage).length")
        assert providers.evaluate('e=>e.clientHeight===e.scrollHeight && e.clientHeight<110')
        edit.click()
        assert (connect.input_value(),read.input_value())==('24','240')
        size=len(calls)
        connect.fill('23')
        read.fill('120')
        save.click()
        dialog.wait_for(state='hidden')
        assert len(calls)==size and engine.timeouts(engine.current)==(23,120)
        tab.reload()
        edit.click()
        assert (connect.input_value(),read.input_value())==('23','120')
        tab.get_by_text('自定义接口',exact=True).click()
        tab.keyboard.press('Escape')
        edit.click()
        assert tab.locator('#editorTitle').inner_text()=='编辑供应商'
        assert tab.locator('#modelId').input_value()=='deepseek-flash'
        assert tab.locator('#keyInput').input_value()==''
        tab.locator('#modelId').fill('changed')
        tab.get_by_text('验证并保存',exact=True).click()
        tab.wait_for_selector('.providerModel bdi:text-is("changed")')
        assert timeouts[-1]==(23,120)
        assert token not in tab.content()
        edit.click()
        tab.get_by_text('自定义接口',exact=True).click()
        tab.locator('#serviceUrl').fill('https://example.invalid/v1')
        tab.locator('#modelId').fill('test')
        tab.get_by_text('测试连接',exact=True).click()
        tab.wait_for_selector('text=请输入当前接口')
        tab.keyboard.press('Escape')
        tab.evaluate("""()=>{
          S.connection.profiles=Array.from({length:12},(_,i)=>({...S.connection,id:String(i),
            name:'供应商'+i+'长名称'.repeat(15),url:'https://example.invalid/'+'a'.repeat(140),model:'model-'.repeat(30)}))
          settings()
          paint()
        }""")
        assert providers.locator('li').first.evaluate('e=>e.classList.contains("inUse")')
        assert providers.evaluate('e=>e.clientHeight===350 && e.children[3].getBoundingClientRect().bottom<=e.getBoundingClientRect().bottom')
        tab.emulate_media(reduced_motion='reduce')
        for width,height in [(1366,768),(768,1024),(844,375),(375,844),(360,720)]:
            tab.set_viewport_size(dict(width=width,height=height))
            for theme in ['light','dark']:
                tab.evaluate('theme=>document.documentElement.dataset.theme=theme',theme)
                assert tab.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert providers.evaluate('e=>e.scrollWidth<=e.clientWidth && e.clientHeight<=350 && e.scrollHeight>e.clientHeight')
                assert providers.evaluate('e=>{e.scrollTop=e.scrollHeight;return e.scrollTop>0 && e.lastChild.getBoundingClientRect().bottom<=e.getBoundingClientRect().bottom+1}')
                edit.click()
                assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth')
                assert tab.locator('#providerSave').bounding_box()['height']>=44
                if width<=375:assert read.bounding_box()['y']>connect.bounding_box()['y']
                tab.keyboard.press('Escape')
        tab.reload()
        tab.get_by_text('断开',exact=True).click()
        tab.locator('#decision .primary').click()
        providers.wait_for(state='hidden')
        add.click()
        assert (connect.input_value(),read.input_value())==('23','120')
        tab.keyboard.press('Escape')
        tab.evaluate('delete S.connection.providerEditor; settings()')
        assert not connect.count() and tab.get_by_text('当前服务版本较旧',exact=False).is_visible()
        assert not errors,errors
        br.close()
        print('Web UI OK')
    srv.shutdown()
    srv.server_close()
    logging.shutdown()
