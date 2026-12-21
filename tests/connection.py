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

with patch.object(engine.requests,'post',service),patch.object(engine.requests,'get',return_value=Response({'data':[{'id':'deepseek-flash'}]})) as models:
    assert client.post('/api/connection',headers={'Origin':'https://elsewhere.invalid',**headers},json={}).status_code==403
    assert engine.timeouts(engine.public())==(10,90)
    custom=dict(connect_timeout=23,read_timeout=240)
    for proto in ('chat','messages','responses'):
        assert connection(protocol=proto,url='https://test.invalid/v1',**custom).status_code==200
        assert timeouts[-1]==(23,240)
    assert not engine.current
    assert connection(action='models',**custom).status_code==200
    assert models.call_args.kwargs['timeout']==(23,240)
    size=len(calls)
    for field,limit in [('connect_timeout',120),('read_timeout',600)]:
        for value in [None,True,0,-1,1.5,'30',limit+1]:
            assert connection(action='save',**{field:value}).status_code==400
    assert connection(action='models',read_timeout=0).status_code==400
    assert len(calls)==size and models.call_count==1
    assert not engine.ENV.exists()
    assert connection(action='save').status_code==200
    assert timeouts[-1]==(10,90)
    legacy=engine.current.copy()
    for key in custom:legacy.pop(key)
    with patch.object(engine,'current',legacy):
        assert engine.timeouts(engine.public())==(10,90)
        assert engine.ask('test','test')['ok'] and timeouts[-1]==(10,90)
    assert connection(action='save',**custom).status_code==200
    assert engine.timeouts(engine.startup())==(23,240)
    assert connection(connect_timeout=1,read_timeout=600).status_code==200
    assert timeouts[-1]==(1,600) and engine.timeouts(engine.public())==(23,240)
    for exc,message in [(engine.requests.ConnectTimeout(),'连接超时（23 秒）'),
                        (engine.requests.ReadTimeout(),'读取超时（240 秒）'),
                        (engine.requests.ConnectionError(engine.ReadTimeoutError(None,'/','test')),'读取超时（240 秒）')]:
        with patch.object(engine,'_post',side_effect=exc):
            resp=connection(**custom)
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
    assert engine.timeouts(engine.public())==(23,240)
    size=len(timeouts)
    assert engine.ocr(Image.new('RGB',(50,50))).endswith('正确')
    assert engine.locate(['判断题','1. 测试描述。','答案：正确'])[1][0]=='判断题'
    q=dict(body='测试描述',type='判断题',candidates=[dict(answer='正确',method='原文')],answer='正确',analysis='')
    assert engine.suggest(q)['candidate']==0
    assert engine.critique(q,'测试')['score']==60
    assert timeouts[size:]==[(23,240)]*4
    assert connection(action='save',remember=False).status_code==200
    assert engine.current['key']==token and not engine.startup()
    assert connection(action='disconnect').status_code==200
    assert not engine.current and not engine.startup()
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
        tab.goto('http://127.0.0.1:'+str(srv.server_port)+'/#ai')
        tab.wait_for_selector('#keyInput')
        tab.screenshot(path=str(base/'connection.png'))
        connect=tab.locator('#connectTimeout')
        read=tab.locator('#readTimeout')
        assert (connect.input_value(),read.input_value())==('10','90')
        assert tab.locator('#keyInput').get_attribute('type')=='password'
        tab.locator('#keyInput').fill(token)
        connect.fill('23')
        read.fill('601')
        size=len(calls)
        tab.get_by_text('测试连接',exact=True).click()
        assert tab.locator('#connectionResult').inner_text().startswith('读取超时')
        assert len(calls)==size
        read.fill('240')
        tab.get_by_text('获取可用模型',exact=True).click()
        tab.wait_for_selector('#modelSelect')
        assert models.call_args.kwargs['timeout']==(23,240)
        tab.get_by_text('测试连接',exact=True).click()
        tab.wait_for_selector('text=测试成功')
        assert timeouts[-1]==(23,240) and not engine.current
        tab.get_by_text('验证并保存',exact=True).click()
        tab.wait_for_selector('text=已连接并保存')
        assert engine.timeouts(engine.startup())==(23,240)
        assert (connect.input_value(),read.input_value())==('23','240')
        assert tab.locator('#keyInput').input_value()==''
        assert token not in tab.content()
        assert not tab.evaluate("Object.keys(localStorage).length+Object.keys(sessionStorage).length")
        read.fill('120')
        tab.get_by_text('自定义接口',exact=True).click()
        assert read.input_value()=='120'
        tab.locator('.connectionCard b').click()
        assert read.input_value()=='240'
        assert tab.locator('#editorTitle').inner_text()=='编辑当前连接'
        assert tab.locator('#modelId').input_value()=='deepseek-flash'
        assert tab.locator('#keyInput').input_value()==''
        tab.locator('#modelId').fill('changed')
        tab.get_by_text('验证并保存',exact=True).click()
        tab.wait_for_selector('.connectionCard b:text-is("changed")')
        assert token not in tab.content()
        tab.get_by_text('自定义接口',exact=True).click()
        tab.locator('#serviceUrl').fill('https://example.invalid/v1')
        tab.locator('#modelId').fill('test')
        tab.get_by_text('测试连接',exact=True).click()
        tab.wait_for_selector('text=请输入当前接口')
        tab.on('dialog',lambda dlg:dlg.accept())
        connect.fill('')
        tab.get_by_text('断开连接',exact=True).click()
        tab.wait_for_selector('text=已断开')
        assert (connect.input_value(),read.input_value())==('10','90')
        tab.set_viewport_size({'width':390,'height':844})
        tab.evaluate("document.documentElement.dataset.theme='dark'")
        assert read.bounding_box()['y']>connect.bounding_box()['y']
        assert tab.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not errors,errors
        br.close()
        print('Web UI OK')
    srv.shutdown()
    srv.server_close()
    logging.shutdown()
