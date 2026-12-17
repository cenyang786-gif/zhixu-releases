from check import *
data="一、判断题\n"+'\n'.join(f'{i}. 第{i}条记录有效。\n答案：正确' for i in range(1,151))
b=upload('150题.txt',data.encode())
print('large',b)
qs=wait(b)
print(len(qs),post('report',f=qs[0]['file'])['failed'])
assert len(qs)==150 and all(q['status']=='已确认' for q in qs)
r=post('new',b=b,mode='随机全量')['r']
upload('新增.txt','判断题\n151. 新资料已上传。\n答案：对'.encode(),b)
visited=set()
for n in range(150):
    row=post('session',r=r,n=n,op='submit',value='正确')
    assert bool(row['run']['done'])==(n==149)
    assert row['result']['score']==100
    visited.add(row['q']['id'])
assert len(visited)==150
assert len(wait(b))==151
r=post('new',b=b,mode='错题优先全量')['r']
assert len(post('session',r=r)['nav'])==151
print('large OK')

