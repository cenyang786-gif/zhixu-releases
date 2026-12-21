"""Cloud connections. Only offsets and labels from model output enter the parser."""
import os,json,re,base64,time,threading,io
from pathlib import Path
from urllib.parse import urlsplit
import requests
from dotenv import dotenv_values,set_key
import win32crypt
from functools import lru_cache
from string import Template

PROMPT_ROOT=Path(__file__).resolve().parent/'static'

class PromptError(ValueError):pass

@lru_cache(maxsize=64)
def _template(name):
    if not re.fullmatch(r'[a-z_]+/[a-z_]+',name):raise PromptError('提示词名称无效')
    try:
        text=(PROMPT_ROOT/('prompt_'+name.replace('/','_')+'.txt')).read_text(encoding='utf-8-sig').strip()
    except (OSError,UnicodeError) as exc:
        raise PromptError(f'无法读取提示词：{name}') from exc
    if not text:raise PromptError(f'提示词为空：{name}')
    return Template(text)

def load_prompt(name,**values):
    template=_template(name)
    try:
        return template.substitute(values)
    except (KeyError,ValueError) as exc:
        raise PromptError(f'提示词变量无效：{name}') from exc


ENV=Path(__file__).resolve().with_name('.env')
TYPES="单项选择题 多项选择题 判断题 填空题 名词解释题 简答题 论述题 计算题 分析题 画图题 编程题 其他题型".split()
DEFAULT='https://api.deepseek.com/chat/completions'
ROUTES={'chat':'chat/completions','messages':'messages','responses':'responses'}
lock=threading.Lock()
gate=threading.BoundedSemaphore(3)
_orig_post=requests.post
_orig_get=requests.get
_http=requests.Session()
_adapter=requests.adapters.HTTPAdapter(pool_connections=8,pool_maxsize=8)
_http.mount('https://',_adapter)
_http.mount('http://',_adapter)
def _post(url,**kw):
    return requests.post(url,**kw) if requests.post is not _orig_post else _http.post(url,**kw)
def _get(url,**kw):
    return requests.get(url,**kw) if requests.get is not _orig_get else _http.get(url,**kw)

class CloudError(ValueError):pass

def endpoint(raw,protocol):
    if protocol not in ROUTES:raise CloudError('请选择接口格式')
    raw=raw.strip().rstrip('/')
    u=urlsplit(raw)
    local_http=u.scheme=='http' and u.hostname in ('127.0.0.1','localhost')
    if ((u.scheme!='https' and not local_http) or not u.hostname or u.username or u.password or u.query or u.fragment
        or '\\' in raw or any(c.isspace() for c in raw)):
        raise CloudError('请填写 HTTPS 接口地址（本机可用 http://127.0.0.1），不要在地址里放密钥或查询参数')
    if not u.path and u.hostname!='api.deepseek.com':raw+='/v1'
    return raw if raw.endswith('/'+ROUTES[protocol]) else raw+'/'+ROUTES[protocol]

def startup():
    # Restore only a connection saved by this installation, never inherited keys.
    if os.getenv('PYTHON_DOTENV_DISABLED','').lower() in ('1','true','yes','on'):return {}
    try:
        value=dotenv_values(ENV,interpolate=False).get('STUDY_AI_DPAPI')
        if not value:return {}
        decoded=win32crypt.CryptUnprotectData(base64.b64decode(value,validate=True),None,None,None,1)[1]
        conf=json.loads(decoded)
        return conf if isinstance(conf,dict) and conf.get('key') else {}
    except Exception:return {}

current=startup()
condition='已配置' if current else '未连接'

def public():
    with lock:
        return dict(model=current.get('model','deepseek-flash'),url=current.get('url',DEFAULT),
            protocol=current.get('protocol','chat'),configured=bool(current),status=condition,
            vision=current.get('vision',True),remember=current.get('remember',True))

def save(conf):
    global current,condition
    stored=conf if conf.get('remember') else {}
    encrypted=win32crypt.CryptProtectData(json.dumps(stored).encode(),'Zhixu',None,None,None,1)
    token=base64.b64encode(encrypted).decode()
    with lock:
        set_key(str(ENV),'STUDY_AI_DPAPI',token)
        current=conf
        condition='已连接' if conf else '未连接'

def configure(d):
    action=d.get('action')
    if action=='disconnect':
        save({})
        return public()
    if action=='models':
        protocol=d.get('protocol','chat')
        url=endpoint(d.get('url',''),protocol)
        key=d.get('key','').strip()
        old=current
        if not key and old.get('url')==url and old.get('protocol')==protocol:key=old['key']
        if not key or not re.fullmatch(r'[!-~]{1,4096}',key):raise CloudError('请先输入当前接口的 API Key')
        models_url=re.sub(r'/(?:chat/completions|messages|responses)$','/models',url)
        headers={'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':'OpenAI/Python 1.0'}
        try:
            r=_get(models_url,headers=headers,timeout=(8,15),allow_redirects=False)
        except requests.Timeout:raise CloudError('获取模型列表超时') from None
        except requests.RequestException:raise CloudError('无法获取模型列表，请检查接口地址和网络') from None
        if r.status_code!=200:
            raise CloudError(f'获取模型失败（HTTP {r.status_code}），可直接在服务商后台查看模型 ID')
        try:
            items=r.json().get('data',[])
            ids=sorted({str(x['id']) for x in items if isinstance(x,dict) and x.get('id')})
        except Exception:
            raise CloudError('该接口未返回标准模型列表，请手动填写模型 ID') from None
        if not ids:raise CloudError('该密钥下未返回可用模型，请检查中转站令牌权限')
        return dict(models=ids)
    if action not in ('test','save'):raise CloudError('未知操作')
    protocol=d.get('protocol')
    url=endpoint(d.get('url',''),protocol)
    model=d.get('model','').strip()
    if not model or len(model)>200:raise CloudError('请填写服务商提供的模型 ID')
    key=d.get('key','').strip()
    old=current
    if not key and old.get('url')==url and old.get('protocol')==protocol:key=old['key']
    if not key or not re.fullmatch(r'[!-~]{1,4096}',key):raise CloudError('请输入当前接口的 API Key')
    candidate=dict(key=key,model=model,url=url,protocol=protocol,vision=bool(d.get('vision')),remember=bool(d.get('remember',True)))
    start=time.monotonic()
    result=ask(load_prompt('common/connection'),load_prompt('common/probe'),config=candidate,budget=1024)
    if result.get('ok') is not True:raise CloudError('服务可达，但未返回预期的 JSON，请检查模型和接口格式')
    if action=='save':save(candidate)
    return dict(**public(),latency=round((time.monotonic()-start)*1000))

def safe_detail(text,secret=''):
    s=re.sub(r'\s+',' ',str(text or '')).strip()
    if secret:s=s.replace(secret,'***')
    return s[:160]

def call(conf,system,text,pictures,budget):
    proto=conf['protocol']
    host=urlsplit(conf['url']).hostname
    payload=dict(model=conf['model'])
    headers={'Authorization':'Bearer '+conf['key'],'Accept':'application/json','User-Agent':'OpenAI/Python 1.0'}
    if pictures and not conf['vision']:raise CloudError('请连接支持图片输入的模型，并勾选图片识别')
    if proto=='messages':
        headers={'x-api-key':conf['key'],'anthropic-version':'2023-06-01','Accept':'application/json','User-Agent':'Anthropic/Python 1.0'}
        parts=[dict(type='text',text=text)]
        for pic in pictures:
            parts.append(dict(type='image',source=dict(type='base64',media_type='image/png',data=pic.split(',',1)[1])))
        payload.update(system=system,messages=[dict(role='user',content=parts)],max_tokens=budget)
    elif proto=='responses':
        parts=[dict(type='input_text',text=text)]+[dict(type='input_image',image_url=pic) for pic in pictures]
        payload.update(instructions=system,input=[dict(role='user',content=parts)],max_output_tokens=budget,store=False)
    else:
        body=text if not pictures else [dict(type='text',text=text)]+[dict(type='image_url',image_url=dict(url=p)) for p in pictures]
        payload['messages']=[dict(role='system',content=system),dict(role='user',content=body)]
        use_completion_tokens=host=='api.openai.com' or bool(re.match(r'^(?:o[1-9]|gpt-5)',conf['model'].lower()))
        payload['max_completion_tokens' if use_completion_tokens else 'max_tokens']=budget
        if host=='api.deepseek.com':
            payload.update(thinking=dict(type='disabled'),response_format=dict(type='json_object'))
    try:
        with gate:
            r=_post(conf['url'],json=payload,headers=headers,timeout=(10,90),allow_redirects=False)
    except requests.Timeout:raise CloudError('连接超时，请检查网络、代理或稍后重试') from None
    except requests.exceptions.SSLError:raise CloudError('SSL 证书验证失败，请检查中转站 HTTPS 证书或本地代理设置') from None
    except requests.exceptions.ProxyError:raise CloudError('本地代理连接失败，请检查系统代理或科学上网软件设置') from None
    except requests.RequestException:raise CloudError('无法连接服务（域名无法解析或服务器拒绝连接），请检查中转站地址和网络') from None
    if r.status_code!=200:
        if r.status_code in (301,302,307,308):
            loc=safe_detail(getattr(r,'headers',{}).get('Location',''),conf['key'])
            raise CloudError(f'HTTP {r.status_code} · 接口发生重定向'+('（目标地址：'+loc+'）' if loc else '，请填写真实接口地址'))
        reason={400:'请求参数或模型不兼容',401:'API Key 无效，请重新输入',402:'账户余额不足',403:'没有访问权限（可能被中转站防火墙拦截或密钥无权调用该模型）',404:'接口路径或模型不存在',422:'模型参数不兼容',429:'调用过于频繁或配额不足',502:'中转站上游网关异常',503:'中转站服务暂不可用'}
        detail=''
        try:
            err=r.json()
            if isinstance(err,dict):
                e=err.get('error')
                msg=e.get('message') if isinstance(e,dict) else (e if isinstance(e,str) else err.get('message') or err.get('msg') or '')
                detail=safe_detail(msg,conf['key'])
        except Exception:
            detail=safe_detail(getattr(r,'text',''),conf['key'])
            if detail.startswith('<'):detail=''
        raise CloudError('HTTP '+str(r.status_code)+' · '+reason.get(r.status_code,'接口暂不可用，请检查地址或稍后重试')+(' · '+detail if detail else ''))
    try:
        data=r.json()
        if proto=='messages':raw=''.join(x.get('text','') for x in data['content'] if x['type']=='text')
        elif proto=='responses':raw=''.join(y['text'] for x in data['output'] for y in x.get('content',[]) if y['type']=='output_text')
        else:
            msg=data['choices'][0]['message']
            c=msg.get('content')
            if isinstance(c,list):raw=''.join(x.get('text','') for x in c if isinstance(x,dict))
            else:raw=c or ''
            if not raw and msg.get('reasoning_content'):
                raise CloudError('模型仅返回了思考内容未输出 JSON，请改用非思考模型或重试')
        result=json.loads(raw[raw.index('{'):raw.rindex('}')+1])
        if not isinstance(result,dict):raise ValueError
        return result
    except CloudError:raise
    except (ValueError,KeyError,AttributeError,IndexError,TypeError):
        raise CloudError('模型响应不完整或格式不兼容，请核对接口格式与模型 ID') from None

def ask(task,content,pictures=(),budget=4096,config=None):
    global condition
    active=config if config is not None else current
    if not active:raise CloudError('请先在「连接 AI」配置云端模型')
    try:
        result=call(active,load_prompt('common/system')+task,content,pictures,budget)
    except CloudError:
        with lock:
            if current is active:condition='连接异常'
        raise
    with lock:
        if current is active:condition='已连接'
    return result

def ocr(image):
    out=io.BytesIO()
    image.thumbnail((3600,3600))
    image.save(out,'PNG')
    pic='data:image/png;base64,'+base64.b64encode(out.getvalue()).decode()
    result=ask(load_prompt('extraction/ocr'),load_prompt('extraction/page'),[pic],budget=8192)
    if not isinstance(result.get('text'),str):raise CloudError('图片识别未返回文字')
    return result['text']

def locate(lines):
    task=load_prompt('extraction/locate',question_types='、'.join(TYPES))
    result={}
    rows=ask(task,'\n'.join(f'{i+1}|{v}' for i,v in enumerate(lines))).get('questions')
    if not isinstance(rows,list):raise CloudError('未收到题目位置列表')
    for row in rows:
        if isinstance(row,list) and len(row)>=2 and type(row[0]) is int and 0<row[0]<=len(lines):
            result[row[0]-1]=(row[1] if row[1] in TYPES else TYPES[-1],
               row[2] if len(row)>2 and isinstance(row[2],str) and row[2] in lines[row[0]-1] else '',
               row[3]-1 if len(row)>3 and type(row[3]) is int and row[0]<=row[3]<=len(lines) else None)
    return result

def suggest(q):
    choices=[dict(编号=i+1,原文=a['answer'],来源=a['method']) for i,a in enumerate(q['candidates'])]
    prompt=load_prompt('extraction/answer_match',question_types='、'.join(TYPES))
    result=ask(prompt,json.dumps(dict(题干=q['body'],题型提示=q['type'],候选=choices),ensure_ascii=False))
    k=result.get('编号')
    t=result.get('知识点')
    return dict(candidate=k-1 if type(k) is int and 0<k<=len(choices) else None,
                type=result['题型'] if result.get('题型') in TYPES else q['type'],
                topic=t if isinstance(t,str) and len(t)<=45 and t in q['body'] else '')

def critique(q,user,pics=()):
    task=load_prompt('grading/subjective')
    short=q.get('type')=='简答题' and not pics
    if short:
        task+=load_prompt('grading/short')
    obj=ask(task,json.dumps(dict(题目=q['body'],标准答案=q['answer'],原解析=q['analysis'],作答=user),ensure_ascii=False),pics)
    if obj.get('可靠') is not True or type(obj.get('覆盖度')) is not int or not 0<=obj['覆盖度']<=100:return None
    note="AI 按原答案的核心意思估分，允许不同表述" if short else "AI 辅助估分，非官方评分 · 请对照原文复核"
    return dict(score=obj['覆盖度'],note=note,points={k:obj.get(k,[]) for k in ['命中','遗漏','错误']})

def tutor(question,message,turns,pictures=()):
    payload=dict(题目=question,本次提问=message,之前的问答=turns)
    obj=ask(load_prompt('assistant/tutor'),json.dumps(payload,ensure_ascii=False),pictures)
    answer=obj.get('answer')
    if not isinstance(answer,str) or not answer.strip() or len(answer)>16000:
        raise CloudError('模型没有返回有效的解答，请重试')
    result=dict(answer=answer.strip())
    if not message and obj.get('mistake'):
        mistake=obj['mistake']
        if not isinstance(mistake,str) or len(mistake)>4000:
            raise CloudError('模型返回的错因分析格式不正确，请重试')
        result['mistake']=mistake.strip()
    return result

def generate_from_points(items,subject=''):
    task=load_prompt('generation/knowledge')
    payload=dict(学科=subject,知识点列表=items)
    obj=ask(task,json.dumps(payload,ensure_ascii=False),budget=4096)
    rows=obj.get('questions')
    return rows if isinstance(rows,list) else []

def generate_from_notes(text,chapter='',subject='',max_count=5,expected=''):
    task=load_prompt('generation/notes',max_count=max_count)
    payload=dict(学科=subject,章节=chapter,期望题型=expected,原文=text)
    obj=ask(task,json.dumps(payload,ensure_ascii=False),budget=4096)
    rows=obj.get('questions')
    return rows if isinstance(rows,list) else []

