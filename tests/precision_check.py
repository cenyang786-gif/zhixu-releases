"""Offline regressions for page boundaries, type constraints and correction tools."""
import os,sys,tempfile,sqlite3,shutil,threading,io
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
tmp=tempfile.TemporaryDirectory()
os.environ.update(STUDY_DATA=tmp.name,PYTHON_DOTENV_DISABLED='1',PORT='0')
for k in ('AI_KEY','DEEPSEEK_API_KEY','STUDY_AI_DPAPI'):os.environ.pop(k,None)
import app,grade,extract,engine,knowledge,documents,word_import,docx,openpyxl
engine.current={}
from engine import TYPES
text='单选题\n1. 以下哪一项正确？\nA.甲\nB.乙\nC.丙\nD.丁\n答案：D'
def parse(pages):
    qs=extract.parse(pages,1)['questions']
    for q in qs:extract.resolve(q)
    return qs
for footer in ['\n1','\n— 12 —','\n第 1 页 共 22 页',' 1','\n1 / 20',' Page 1 of 10','第1页']:
    q,=parse([(text+footer,'文字')])
    assert grade.grade(q,'D')['score']==100 and grade.grade(q,'C')['score']==0,(footer,q)
q,=parse([('单选题\n1. 请选择\nA.一\nB.二\n— 1 —','文字'),('单选题\nC.三\nD.四\n答案：Ｄ\n2','文字')])
assert grade.grade(q,'D')['score']==100,q
q,=parse([('填空题\n1. ____\n答案：\n1','文字')])
assert q['answer']=='1'
q,=parse([(text[:-1]+'0','OCR')])
assert q['status']=='答案待确认' and '易混' in app.health(q)[0]
q,=parse([('多选题\n1. 【单选题】以下哪一项正确？\nA. C语言 B.硬盘 C.内存 D.丁\n答案：D','文字')])
assert q['type']==TYPES[0] and grade.grade(q,'D')['score']==100
for header in ['一、多项选择题','【多选】','题型：多选题','多选题知识点']:
    assert extract.heading_type(header)==TYPES[1],header
rows=[['题型','选项D','正确答案','题干','B选项','选项A','C','知识点','页码'],['单选','丁','D','以下哪一项正确？','乙','甲','丙','应用',7]]
q,=parse([(documents.sheet(rows),'工作表 测试')])
assert q['type']==TYPES[0] and q['topic']=='应用' and grade.grade(q,'D')['score']==100,q
folder=Path(tmp.name)
path=folder/'table.docx'
doc=docx.Document()
tbl=doc.add_table(rows=2,cols=len(rows[0]))
for i,row in enumerate(rows):
    for j,v in enumerate(row):tbl.cell(i,j).text=str(v)
doc.save(path)
q,=word_import.structured(path,[(text,'文字')],1)['questions']
extract.resolve(q)
assert grade.grade(q,'D')['score']==100
doc=docx.Document()
doc.add_paragraph('一、选择')
for i in range(1,4):
    p=doc.add_paragraph('（%d）网络分层中最底层是'%i)
    p.add_run('物理层').underline=True
doc.save(path)
qs=word_import.structured(path,[('\n'.join(p.text for p in doc.paragraphs),'文字')],1)['questions']
assert len(qs)==3 and all(q['type']==TYPES[0] and q['anchor']==['物理层'] for q in qs)
good=dict(id=0,type=TYPES[0],body='最底层为？\nA.物理层\nB.应用层\nC.传输层\nD.网络层',answer='A')
with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'generate_from_points',side_effect=[[dict(good,type=TYPES[3])],[good]]) as gen:
    assert knowledge.enrich_questions(qs[:1],[],1)[0]==1
    assert gen.call_count==2 and gen.call_args.args[0][0]['期望题型']==TYPES[0]
assert not knowledge.validate_generated(dict(good,answer='D12'))
assert not knowledge.validate_generated(dict(good,answer='B'),anchors=['物理层'])
assert not knowledge.validate_generated(dict(good,body=good['body']+'\nE.页脚'))
chunks=knowledge.build_note_chunks([('一、判断题\n程序运行时会占用内存。\n二、多选题\n进程的基本状态有就绪、运行和阻塞。','文本')])
assert [x[3] for x in chunks]==TYPES[2:3]+TYPES[1:2]
print('PASS footer handling, OCR uncertainty, document/table types, targeted retry, anchored choices')
def formats():
    fixtures=root/'tests/fixtures'
    for ext in documents.FORMATS:
        path=folder/('case-'+ext+'.'+ext)
        source=fixtures/(('scan.' if ext in ['jpg','jpeg','png'] else 'sample.')+ext)
        if not source.exists():continue
        shutil.copy2(source,path)
        with patch.object(documents,'ocr',return_value=text+'\n1'):
            pages=list(documents.pages(path))
        qs=parse(pages)
        assert len(qs)==1 and qs[0]['type']==(TYPES[0] if ext in ['jpg','jpeg','png'] else TYPES[2]),(ext,qs)
        print('PASS',ext,pages[0][1])
if '--office' in sys.argv:formats()
import pymupdf
with pymupdf.open() as pdf:
    p=pdf.new_page()
    for x,y,n in ((40,50,1),(340,50,3),(40,170,2),(340,170,4)):
        p.insert_text((x,y),str(n)+'. Test question?\nA. foo B. bar')
    import re
    assert re.findall(r'(?m)^(\d)\.',documents.pdf_page(pdf,0)[0])==list('1234')
client=app.app.test_client()
def req(op,/,err=False,**kw):
    r=client.post('/api/'+op,json=kw,headers={'X-Study':'1'})
    assert r.status_code==(400 if err else 200),(op,r.status_code,r.text[:150])
    return r.json
with app.db(True) as c:
    other=app.put(c,'banks',name='章节')
    fid=app.put(c,'files',name='分章.txt',path='分章.txt',b=other,subject='测试',state='待核对')
    sample='第一章\n1. 第一题？\nA.甲 B.乙\n第二章\n1. 第二题？\nA.甲 B.乙\n参考答案\n第一章\n1.A\n第二章\n1.B'
    report=extract.parse([(sample,'文本')],fid)
    for q in report.pop('questions'):app.put(c,'questions',b=other,f=fid,data=app.dump(q))
    c.execute('update files set report=? where id=?',(app.dump(report),fid))
    app.match(c,other)
    assert [app.load(x[0])['answer'] for x in c.execute('select data from questions where b=? order by id',(other,))]==['A','B']
    c.execute('delete from banks where id=?',(other,))
with app.db(True) as c:
    b=app.put(c,'banks',name='测试')
    f=app.put(c,'files',name='测试.txt',path='测试.txt',subject='测试',b=b,state='待核对')
    app.put(c,'pages',f=f,p=1,txt=text,mode='文本')
    q,=extract.parse([(text,'文本')],f)['questions']
    extract.resolve(q)
    i=app.put(c,'questions',f=f,b=b,data=app.dump(q))
    j=app.put(c,'questions',f=f,b=b,data=app.dump(dict(q,status='答案待确认',answer='')))
    r=app.put(c,'runs',b=b,mode='顺序全量',started=100,deadline=0,subject='测试')
    app.put(c,'items',r=r,n=0,q=i)
assert len(req('report',f=f)['health'])==1
assert req('repair',f=f)['fixed']==1
assert req('duplicates',b=b)['groups']
req('merge',b=b,keep=i,ids=[i,j])
assert len(req('state')['questions'])==1 and req('duplicates',b=b)['merged']
req('unmerge',id=j)
req('edit-answer',id=i,type=TYPES[0],stem='更正题干',choices=['甲','乙'],answer='D',err=True)
req('edit-answer',id=i,type=TYPES[0],stem='更正题干',choices=['甲','乙','C. 中的 A. 是内容'],answer='C')
assert req('session',r=r)['q']['stem']=='更正题干'
book=openpyxl.load_workbook(io.BytesIO(client.get('/export/'+str(b)).data))
assert book.active['C2'].value=='更正题干' and book.active['L2'].value=='C'
req('undo-edit',id=i)
assert req('detail',id=i)['answer']=='D'
req('session',r=r,op='submit',value='A')
req('cause',r=r,n=0,cause='识别有误')
assert req('state')['questions'][0]['wrong']==0
req('cause',r=r,n=0,cause='自己做错')
assert req('state')['questions'][0]['wrong']==1
app.init()
backup,=list((folder/'backups').glob('*.sqlite3'))
with sqlite3.connect(backup) as c:assert c.execute('select count(*) from questions').fetchone()[0]==2
c.close()
with app.db(True) as c:
    scan=app.put(c,'files',name='扫描.jpg',path='扫描.jpg',subject='测试',b=b,state='待核对')
    app.put(c,'pages',f=scan,p=1,txt=text,mode='OCR')
    q,=extract.parse([(text,'OCR')],scan)['questions']
    extract.resolve(q)
    app.put(c,'questions',b=b,f=scan,data=app.dump(q))
with patch.object(engine,'current',{'vision':True}),patch.object(documents,'preview'),patch.object(engine,'ocr',side_effect=[text[:-1]+'A',text]):
    assert req('repair',f=scan)['fixed']==0
    assert req('repair',f=scan)['fixed']==1
print('PASS diagnostics, targeted repair, reversible merge, edit/undo, export, causes, backup')
if '--browser' in sys.argv:
    from playwright.sync_api import sync_playwright,expect
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    with sync_playwright() as pw:
        br=pw.chromium.launch(channel='chrome',headless=True)
        page=br.new_page()
        page.set_default_timeout(5500)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False,version='1.3.12')))
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/#practice/'+str(r))
        def click(label):page.get_by_role('button',name=label,exact=True).first.click()
        click('修改选项')
        page.get_by_label('选项 D',exact=True).fill('丁改')
        click('添加选项')
        page.get_by_label('选项 E',exact=True).fill('补充')
        click('保存答案')
        expect(page.locator('#answers')).to_contain_text('丁改')
        expect(page.locator('#answers')).to_contain_text('补充')
        click('查看原文')
        expect(page.locator('.compareText mark')).to_have_text('D')
        page.keyboard.press('Escape')
        page.evaluate("go('report/%d')"%f)
        expect(page.locator('#main')).to_contain_text('导入体检')
        assert not errors,errors
        br.close()
    server.close()
    print('PASS browser option editing, original highlighting and report')
