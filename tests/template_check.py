"""Export, edit and re-import each shipped template through the UI in an isolated bank."""
import io,logging,os,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
import docx,openpyxl
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
    folder=Path(tmp)
    os.environ.update(STUDY_DATA=str(folder/'data'),PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=tmp)
    stack.callback(logging.shutdown)
    import app,documents
    app.engine.current={}
    app.timer=lambda:None
    examples=documents.template_examples()
    assert [row['题型'] for row in examples]==app.TYPES
    forbidden=[]
    for mod,fn in [(app.extract,'parse'),(app.knowledge,'enrich_questions'),(app.word_import,'structured'),(app.documents,'pages')]:
        forbidden.append(stack.enter_context(patch.object(mod,fn,side_effect=AssertionError(fn))))
    server=app.open_server()
    stack.callback(server.close)
    threading.Thread(target=server.run,daemon=True).start()
    client=app.app.test_client()
    def upload(filename,data):
        return client.post('/upload',data={'files':(io.BytesIO(data),filename),'template_only':'1'},headers={'X-Study':'1'})
    assert upload('普通.txt',b'plain').status_code==400
    for name,mod in [('标准答案',{'标准答案':'D 2'}),('单选',{'标准答案':'AB'}),('选项',{'选项B':''}),('判断',{'标准答案':'也许'}),('填空',{'标准答案':'8'}),('学科',{'学科':''})]:
        row=examples[{'判断':2,'填空':3}.get(name,0)]|mod
        raw=('# '+documents.TEMPLATE_TITLE+'\n'+documents.template_text(row)).encode()
        res=upload('测试.txt',raw)
        assert res.status_code==400 and name in res.json['error'],res.json
    assert client.get('/templates/other').status_code==404
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':1280,'height':930})
        page.set_default_timeout(9000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
        home=f'http://127.0.0.1:{server.effective_port}/'
        page.goto(home)
        page.get_by_role('button',name='导入资料').click()
        tip=page.get_by_text('建议先按模板编辑文件，再上传')
        expect(tip).to_be_in_viewport()
        assert tip.bounding_box()['y']<page.locator('#target').bounding_box()['y']
        page.locator('#modal').screenshot(path=str(root/'tests/template-tip.png'))
        page.fill('#newName','模板回传测试')
        page.check('#templateOnly')
        page.click('.templates button')
        for ty in app.TYPES:
            page.select_option('#sampleType',ty)
            expect(page.locator('.sampleKey')).to_contain_text('标准答案')
        page.select_option('#sampleType',app.TYPES[1])
        page.locator('#modal').screenshot(path=str(root/'tests/templates.png'))
        page.set_viewport_size({'width':375,'height':720})
        assert page.locator('#modal').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.set_viewport_size({'width':1280,'height':930})
        page.click('.templates button')
        paths=[]
        def stem(i):return '练习 '+str(i+1)+'　'+examples[i]['题干']
        def subject(i):return ['计算机基础','信息技术'][i%2]
        for ext in ['docx','xlsx','txt']:
            with page.expect_download() as info:page.click('.templates a[href$="'+ext+'"]')
            path=folder/info.value.suggested_filename
            info.value.save_as(path)
            assert path.suffix=='.'+ext
            paths.append(path)
            res=upload(path.name,path.read_bytes())
            assert res.status_code==400 and '示例' in res.json['error'],res.json
            if ext=='docx':
                doc=docx.Document(path)
                assert len(doc.tables)==12
                for i,t in enumerate(doc.tables):
                    t.cell(1,1).text=subject(i)
                    t.cell(4,1).text=stem(i)
                doc.save(path)
            elif ext=='xlsx':
                book=openpyxl.load_workbook(path)
                sheet=book.active
                assert sheet.data_validations.count==1
                for i in range(12):
                    sheet.cell(i+4,2,subject(i))
                    sheet.cell(i+4,5,stem(i))
                book.save(path)
                book.close()
            else:
                content=path.read_text('utf-8-sig')
                for i,row in enumerate(examples):
                    content=content.replace(documents.template_text(row),
                        documents.template_text(row|{'题干':stem(i),'学科':subject(i)}))
                path.write_text(content+'\n'+documents.template_text(examples[0]),'utf-8-sig')
        expect(page.locator('#newName')).to_have_value('模板回传测试')
        page.set_input_files('#uploads',paths)
        expect(page.locator('.courseInput')).to_have_count(3)
        page.get_by_role('button',name='开始导入').click()
        page.wait_for_function("()=>S?.questions.length===36",timeout=18000)
        for f in page.evaluate('()=>S.files'):
            with app.db() as c:
                rows=app.allrows(c,'select id,data from questions where f=? order by id',f['id'])
                assert len(rows)==12
                listed={item['id']:item for item in app.listing(c)}
                for i,item in enumerate(rows):
                    q=app.load(item['data'])
                    row=examples[i]
                    assert listed[item['id']]['subject']==subject(i)
                    assert q['type']==row['题型'] and q['answer']==row['标准答案'] and q['analysis']==row['解析']
                    assert q['topic']==row['知识点'] and q['chapter']==row['章节']
                    assert app.has_memory_answer(q) and q['status']=='已确认'
                    if i<2:assert app.extract.option_fields(q)==(stem(i),[row[k] for k in documents.OPTION_FIELDS if k in row])
                    else:assert q['body']==stem(i)
                    if i<4:assert app.grade.grade(q,['8','1024'] if i==3 else q['answer'])['score']==100
            app.reparse_file(f['id'])
            page.goto(home+'#report/'+str(f['id']))
            expect(page.get_by_text('导入时已逐题核对 12 题',exact=True)).to_be_visible()
            with app.db() as c:
                assert [row['data'] for row in rows]==[r[0] for r in c.execute('select data from questions where f=? order by id',(f['id'],))]
        assert not errors,errors
        assert not any(m.called for m in forbidden)
        browser.close()
        print('PASS 3 downloads, 36/36 exact records, reparse, 2 subjects, code, grading, errors, skips, no AI')
