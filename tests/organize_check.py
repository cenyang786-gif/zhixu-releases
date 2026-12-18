"""Exercise template review with a mock provider and a disposable bank."""
from contextlib import ExitStack
from pathlib import Path
import io,logging,os,sys,tempfile,threading,time
import openpyxl
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
    os.environ.update(STUDY_DATA=str(Path(tmp)/'data'),PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=tmp)
    stack.callback(logging.shutdown)
    import app,engine,documents
    app.timer=lambda:None
    engine.current=dict(model='测试模型',vision=True)
    def mock_ask(task,content,**kw):
        assert '单项选择题' in task and '1|一、单选题' in content
        return dict(questions=[
            dict(start=2,end=6,key=7,subject='计算机基础',type='单项选择题',stem='负责执行计算机指令的是（ ）。',
                 options=['显示器','键盘','鼠标','处理器'],answer='D',chapter='硬件',topic='CPU'),
            dict(start=8,end=8,key=9,subject='',type='判断题',stem='内存属于外部存储器。',answer='正确'),
            dict(start=10,end=10,key=11,subject='计算机基础',type='简答题',stem='什么是操作系统？',answer='原文没有的内容')])
    engine.ask=mock_ask
    src=Path(tmp)/'计算机复习题.txt'
    material='一、单选题\n1. 负责执行计算机指令的是（ ）。\nA. 显示器\nB. 键盘\nC. 鼠标\nD. 中央处理器\n标准答案：D\n2. 判断题：内存属于外部存储器。\n答案：错误\n3. 简答题：什么是操作系统？\n答案：管理计算机资源的系统软件。'
    src.write_text(material,encoding='utf8')
    def counts():
        with app.db() as c:return [c.execute('select count(*) from '+t).fetchone()[0] for t in ('banks','files','questions')]
    client=app.app.test_client()
    headers={'X-Study':'1'}
    assert client.post('/templates/confirmed',json={'rows':[]},headers=headers).status_code==400
    custom=[{**r,'题干':'练习 '+r['题干']} for r in documents.template_examples()]
    custom[-1]['标准答案']='=SUM(A1:A4)'
    res=client.post('/templates/confirmed',json={'rows':custom},headers=headers)
    assert res.status_code==200,res.json
    wb=openpyxl.load_workbook(io.BytesIO(res.data))
    assert wb.active['F15'].data_type=='s' and wb.active['F15'].value=='=SUM(A1:A4)'
    wb.close()
    lines=app.extract.template_parts([('\n'.join(material for _ in range(30)),'文本')])
    assert [i for part in lines for i in range(part['first'],part['last']+1)]==list(range(1,331))
    assert len(lines)>2
    refs={1:(1,'1. 哪个正确？'),2:(1,'正确答案：错误'),3:(2,'参考答案：1.D 2.A')}
    assert app.extract.template_answer(refs,1,2,app.TYPES[2],'正确')==''
    assert app.extract.template_answer(refs,1,2,app.TYPES[2],'×')=='错误'
    assert app.extract.template_answer(refs,1,3,app.TYPES[0],'A')==''
    assert app.extract.template_answer(refs,1,3,app.TYPES[0],'D')=='D'
    server=app.open_server()
    worker=threading.Thread(target=server.run,daemon=True)
    worker.start()
    stack.callback(worker.join,3)
    stack.callback(server.trigger.pull_trigger,server.close)
    stack.callback(server.task_dispatcher.shutdown)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1280,height=940))
        page.set_default_timeout(6500)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/')
        page.get_by_role('button',name='导入资料',exact=True).first.click()
        page.fill('#newName','复习题库')
        page.set_input_files('#uploads',src)
        page.check('#templateOnly')
        page.check('#organizeTemplate')
        expect(page.locator('#templateOnly')).not_to_be_checked()
        page.on('dialog',lambda d:d.accept())
        out=root/'dist'/'待核对演示'
        out.mkdir(parents=True,exist_ok=True)
        def start():
            page.get_by_role('button',name='开始整理并核对').click()
            expect(page.locator('.reviewList button')).to_have_count(3)
            expect(page.locator('#acceptDraft')).to_have_count(0)
            page.locator('#modal').screenshot(path=str(out/'整理后核对总览.png'))
            page.get_by_role('button',name='开始核对',exact=True).click()
            expect(page.locator('#acceptDraft')).to_be_visible()
        start()
        assert counts()==[0,0,0]
        page.keyboard.press('Escape')
        expect(page.locator('#newName')).to_have_value('复习题库')
        start()
        answer=page.locator('[data-key="标准答案"]')
        expect(answer).to_have_value('D')
        expect(page.locator('.sourceKey')).to_have_text('标准答案：D')
        expect(page.locator('#importSheet')).to_be_disabled()
        page.fill('[data-key="选项D"]','中央处理器')
        page.locator('#modal').screenshot(path=str(out/'AI整理成模板.png'))
        page.set_viewport_size(dict(width=375,height=720))
        assert page.locator('#modal').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.set_viewport_size(dict(width=1280,height=940))
        answer.fill('AC')
        page.click('#acceptDraft')
        expect(page.locator('#draftError')).to_contain_text('单选')
        answer.fill('D')
        page.click('#acceptDraft')
        expect(page.locator('#reviewIndex')).to_have_value('1')
        expect(page.locator('[data-key="学科"]')).to_have_value('计算机基础')
        expect(answer).to_have_value('')
        page.click('#prevDraft')
        expect(page.locator('#reviewIndex')).to_have_value('0')
        page.fill('[data-key="题干"]','负责执行计算机指令的部件是（ ）。')
        expect(page.locator('#importSheet')).to_be_disabled()
        page.click('#acceptDraft')
        expect(page.locator('#reviewIndex')).to_have_value('1')
        page.click('#skipDraft')
        expect(page.locator('#reviewIndex')).to_have_value('2')
        expect(answer).to_have_value('')
        page.click('#acceptDraft')
        expect(page.locator('#draftError')).to_contain_text('标准答案')
        answer.fill('管理计算机资源的系统软件。')
        page.fill('[data-key="学科"]','操作系统')
        page.click('#acceptDraft')
        expect(page.locator('.reviewList')).to_be_visible()
        assert src.read_text('utf8')==material and counts()==[0,0,0]
        with page.expect_download() as download:page.click('#saveSheet')
        path=Path(tmp)/'accepted.xlsx'
        download.value.save_as(path)
        rows=documents.template_rows(path)
        assert len(rows)==2 and rows[0][1]['选项D']=='中央处理器'
        assert rows[0][1]['标准答案']=='D' and rows[1][1]['学科']=='操作系统'
        assert counts()==[0,0,0]
        page.click('#importSheet')
        expect(page.locator('#modal')).not_to_be_visible()
        for _ in range(100):
            if counts()==[1,1,2]:break
            time.sleep(.08)
        assert counts()==[1,1,2],counts()
        with app.db() as c:
            f=app.get(c,'files',1)
            assert app.load(f['report'])['verified']==2
            assert set(x['subject'] for x in app.listing(c))=={'计算机基础','操作系统'}
        # File one spans sections. Delay its last section until retry and finish the other file first.
        calls=[]
        def mock_parts(task,content,**kw):
            n=21 if '起始行范围 21 至' in content else 1
            other='另一文件' in content
            calls.append((other,n))
            if n==21 and calls.count((False,21))==1:raise engine.CloudError('测试本段失败')
            def draft(i,subject=''):
                return dict(start=i,end=i,key=i+1,subject=subject,type='判断题',stem='另一文件' if other else '原文第 '+str(i)+' 行',answer='正确')
            if other or n==21:return dict(questions=[draft(n)])
            return dict(questions=[draft(1),draft(3,'数据库原理'),draft(5)])
        engine.ask=mock_parts
        page.goto('http://127.0.0.1:'+str(server.effective_port)+'/')
        page.get_by_role('button',name='导入资料',exact=True).first.click()
        first='\n'.join(f'{i}. 第{i}题\n答案：正确' for i in range(1,12))
        page.set_input_files('#uploads',[
            dict(name='软件工程期末.txt',mimeType='text/plain',buffer=first.encode()),
            dict(name='资料二.txt',mimeType='text/plain',buffer='1. 另一文件\n答案：正确'.encode())])
        page.check('#organizeTemplate')
        page.get_by_role('button',name='开始整理并核对').click()
        expect(page.locator('#retryPart')).to_be_visible()
        assert calls==[(False,1),(False,21),(True,1)],calls
        expect(page.locator('.reviewList button')).to_have_count(4)
        page.click('[data-jump="0"]')
        subject=page.locator('[data-key="学科"]')
        expect(subject).to_have_value('软件工程')
        subject.fill('自定义科目')
        page.click('#acceptDraft')
        expect(page.locator('#reviewIndex')).to_have_value('1')
        expect(subject).to_have_value('数据库原理')
        page.click('#skipDraft')
        expect(subject).to_have_value('自定义科目')
        page.click('#showOverview')
        page.click('#retryPart')
        expect(page.locator('.reviewList button')).to_have_count(5)
        expect(page.locator('#counts')).to_contain_text('已确认 1 题')
        assert calls==[(False,1),(False,21),(True,1),(False,21)]
        page.set_viewport_size(dict(width=375,height=720))
        assert page.locator('#modal').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.set_viewport_size(dict(width=1280,height=940))
        page.click('[data-jump="3"]')
        expect(subject).to_have_value('自定义科目')
        page.click('#acceptDraft')
        expect(page.locator('#reviewIndex')).to_have_value('4')
        expect(subject).to_have_value('')
        page.click('#acceptDraft')
        expect(page.locator('[data-jump="4"]')).to_contain_text('未分类')
        expect(page.locator('#counts')).to_contain_text('已确认 3 题')
        assert counts()==[1,1,2]
        print('PASS full batch before review, file subject fallback, isolation, unclassified, ordered retry, no lost confirmations')
        assert not errors,errors
        browser.close()
        print('PASS provider stub, 12 types, evidence, edit invalidation, skip, cancel, XLSX round trip, no early writes, subjects, mobile')
