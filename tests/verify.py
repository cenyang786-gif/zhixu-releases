import sys,time,requests,sqlite3
from pathlib import Path
import check
check.BASE='http://127.0.0.1:'+sys.argv[1]
from check import post,upload,wait
def expect_error(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("unexpected success")
if __name__=='__main__':
    b=upload('ocr.png',Path("tests/fixtures/scan.png").read_bytes())
    rows=wait(b)
    assert len(rows)==1 and rows[0]['status']=='答案待确认'
    i=rows[0]['id']
    q=post("detail",id=i)
    f=q['file']
    pg=post('page',p=1,f=f)
    assert pg['visual'] and '正确' in pg['txt']
    assert requests.get(check.BASE+f'/source/{f}').content==Path('tests/fixtures/scan.png').read_bytes()
    data=dict(id=i,f=f,page=1,body=q['body'],num=q['num'],chapter='',topic='',type='判断题',af=f,ap=1,analysis='')
    expect_error(lambda:post("verify",**data,answer='伪造答案'))
    post('verify',**data,answer='正确',crop=[.01,.2,.88,.55])
    expect_error(lambda:post('check',f=f,count=2))
    post('check',f=f,count=1)
    r=post('new',b=b,mode='顺序全量')['r']
    s=post('session',r=r)
    assert s['q']['image'].startswith('data:image/png') and not s['ref']
    assert post('session',r=r,op='reveal')['ref']['answer']=='正确'
    print("crop and source validation OK")
    b=upload('测试.txt','判断题\n1. 判断描述。\n答案：对\n答案：错\n2. 条件成立。（√）'.encode())
    rows=wait(b)
    assert len(rows)==2 and all(q['status']=='答案待确认' for q in rows),rows
    assert '√' not in rows[1]['body']
    print("conflict and embedded hiding OK")
    b2=upload('原始题.docx',Path('tests/fixtures/sample.docx').read_bytes())
    rows=wait(b2)
    assert rows[0]['type']=='判断题'
    r=post('new',b=b2,mode='模拟考试',minutes=1,count=1)['r']
    post('session',r=r,op='draft',value='正确')
    print('exam',r)
    b3=upload('跨页.pdf',Path('tests/fixtures/text.pdf').read_bytes())
    rows=wait(b3)
    rr=post('new',b=b3,mode='顺序全量')['r']
    q=post('session',r=rr,op='submit',value='B')
    assert q['result']['source']['page']==2 and q['result']['score']==100
    post('bank',act='rename',b=b,name='重命名')
    post('bank',act='merge',b=b,dest=b3)
    assert len(wait(b3))==3
    post('bank',act='delete',b=b3)
    assert not any(x['r']==rr for x in post('state')['history'])
    print('pdf and bank operations OK')
    time.sleep(64)
    state=post('state')
    assert next(x for x in state['runs'] if x['id']==r)['done']
    assert post('session',r=r)['result']['score']==100
    print('deadline OK')


