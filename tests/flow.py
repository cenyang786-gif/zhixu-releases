from check import *
def exercise(b):
    qs=wait(b)
    assert len(qs)==14 and len(set(x['type'] for x in qs))==12
    answers=['B','DB','正确','错误','正确',['蓝',' 绿 色。'],'阅读材料，理解知识。']+['作答']*7
    def session(n,op='read',**d):return post('session',r=r,n=n,op=op,**d)
    for mode in ['顺序全量','随机全量','错题优先全量']:
        r=post('new',b=b,mode=mode)['r']
        seen=set()
        for n in range(len(qs)):
            s=session(n)
            assert s['ref']==None and 'answer' not in s['q'] and not s['run']['done']
            q=s['q']
            idx=next(i for i,x in enumerate(qs) if x['id']==q['id'])
            if '错题优先' in mode and n==0:assert idx==0
            assert q['id'] not in seen
            seen.add(q['id'])
            if n==2:
                session(n,'draft',value=answers[idx])
                assert post('session',r=r)['value']==answers[idx]
            val=answers[idx] if mode=='顺序全量' or idx!=6 else '阅读材料，理解知识，巩固练习。'
            res=session(n,'submit',value=val)
            if n==0:assert session(n,'submit',value='A')['result']==res['result']
            score=res['result']['score']
            if idx==6:print('简答',res['result'])
            else:assert score==[0,100,100,100,None,100,0,None,None,None,None,None,None,None][idx],res
            if idx==0:assert res['result']['source']['page']==2
        assert res['run']['done'] and len(seen)==len(qs)
        print(mode,'OK')
    state=post('state')
    rows=[q for q in state['questions'] if q['b']==b]
    assert rows[0]['wrong'] and rows[1]['master']
    assert all(x['attempts']==3 for x in rows),rows
    r=post('new',b=b,mode='智能复习')['r']
    assert session(0)['q']['id']==rows[0]['id']
    post('flag',id=rows[0]['id'],k='fav')
    r=post('new',b=b,mode='收藏题目')['r']
    assert len(session(0)['nav'])==1
    r=post('new',b=b,mode='模拟考试',minutes=1,count=3,type='判断题')['r']
    for n,ans in enumerate(['正确','正确','错误']):
        assert not session(n,'reveal')['ref']
        session(n,'draft',value=ans)
    assert session(1,'mark')['nav'][1]['marked']
    s=session(2,'finish')
    assert [row['score'] for row in s['nav']]==[100,0,None]
    print('模拟考试 OK')
    qa=wait(b)
    post('check',f=qa[0]['file'],count=len(qa))
    print('checked')
if __name__=='__main__':
    b=int(sys.argv[1]) if len(sys.argv)>1 else upload('混合.txt',TEXT.encode())
    exercise(b)

