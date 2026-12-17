import requests,sys,time
from pathlib import Path
BASE='http://127.0.0.1:8766'
def post(endpoint,**d):
    r=requests.post(BASE+'/api/'+endpoint,json=d,headers={'X-Study':'1'})
    if not r.ok:raise ValueError(r.text)
    return r.json()
def upload(name,content,b=0):
    r=requests.post(BASE+'/upload',files={'files':(name,content)},data={'b':b},headers={'X-Study':'1'})
    assert r.ok,r.text
    return r.json()['b']
def wait(b):
    for _ in range(1200):
        s=post('state')
        fs=[f for f in s['files'] if f['b']==b]
        if all(f['state'] in ('待核对','已核对','解析失败') for f in fs):
            return [q for q in s['questions'] if q['b']==b]
        time.sleep(.5)
    raise TimeoutError()
TEXT="""第一章 基础
一、单项选择题
1. 选择甲？
A. 甲
B. 乙
C. 丙
D. 丁
二、多项选择题
4. 选择乙和丁？
A. 甲 B. 乙 C. 丙 D. 丁
答案：BD
解析：原文的解析
三、判断题
5. 一加一等于二。
答案：正确
6. 一加一等于三。
答案：×
7. 缺少答案。
四、填空题
10. 天是____，草是____。
答案：蓝色|蓝；绿色
五、简答题
15. 简述本课的目标。
答案：阅读材料，理解知识，巩固练习。
六、画图题
19. 画出一个圆。
七、编程题
20. 编写一个函数。
八、名词解释题
21. 名词解释：数据。
九、分析题
22. 分析案例。
十、计算题
23. 计算总数。
十一、论述题
24. 论述关系。
十二、其他题型
25. 配对。
参 考
参考答案
1. A"""
if __name__=='__main__':
    b=upload('混合题型.txt',TEXT.encode())
    print('bank',b)
    qs=wait(b)
    print([(q['num'],q['type'],q['body'],q['status']) for q in qs])
    print(post('report',f=qs[0]['file']))
    for name in ['text.pdf','sample.doc','sample.docx','sample.xls','sample.xlsx','sample.ppt','sample.pptx','scan.png','scan.jpg','scan.jpeg','scan.pdf']:
        f=Path('tests/fixtures')/name
        qb=upload(name,f.read_bytes())
        rows=wait(qb)
        print(name,len(rows),[(x['type'],x['status']) for x in rows])
    print('DONE')


