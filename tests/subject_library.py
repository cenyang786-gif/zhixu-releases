"""Subject-only batch uploads, isolation and page history on disposable data."""
import io,logging,os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
out=root/'dist'/'学科导入演示'
out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(STUDY_DATA=tmp,PYTHON_DOTENV_DISABLED='1',LOCALAPPDATA=tmp)
    import app
    app.engine.current={}
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    client=app.app.test_client()
    headers={'X-Study':'1'}
    with app.db(True) as c:
        normal=app.put(c,'banks',name='我的学科',time=1)
    def send(**extra):
        return client.post('/upload',data=dict(destination='subjects',files=(io.BytesIO(b'sample'),'test.txt'),**extra),headers=headers)
    assert send(b=str(normal)).status_code==400
    assert send(subjects='*').status_code==400
    with app.db() as c:assert not app.subject_library(c)
    for route in ['/upload/organize','/templates/confirmed','/api/check-template','/api/organize-part']:
        assert client.post(route,json={},headers=headers).status_code in (404,405)
    raw=app.documents.template_file('xlsx',[
        dict(题型='判断题',学科='软件工程',题干='螺旋模型强调风险分析。',标准答案='正确'),
        dict(题型='判断题',学科='计算机网络',题干='交换机是网络设备。',标准答案='正确')])
    def txt(name,question):
        return dict(name=name+'.txt',mimeType='text/plain',buffer=('判断题\n1. '+question+'\n答案：正确').encode())
    files=[txt('软件工程复习','需求分析是软件开发过程的一部分。'),
           txt('软件工程练习','软件测试可以发现缺陷。'),
           txt('讲义','虚拟机可以运行操作系统。'),
           dict(name='跨学科复习.xlsx',mimeType='application/octet-stream',buffer=raw)]
    srv=make_server('127.0.0.1',0,app.app,threaded=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1310,height=1000))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            p.set_default_timeout(7000)
            p.goto(f'http://127.0.0.1:{srv.server_port}/')
            def click(label):p.get_by_role('button',name=label,exact=True).first.click()
            click('导入资料')
            expect(p.locator('#organizeTemplate')).to_have_count(0)
            p.select_option('#target',str(normal))
            p.set_input_files('#uploads',files)
            p.locator('.courseInput').nth(2).fill('虚拟化')
            click('按学科分别导入')
            expect(p.locator('#target')).to_be_hidden()
            expect(p.locator('#newName')).to_be_hidden()
            expect(p.locator('.courseInput').first).to_have_value('软件工程')
            expect(p.locator('.courseInput').nth(2)).to_have_value('虚拟化')
            p.set_viewport_size(dict(width=1310,height=1320))
            p.locator('#modal').screenshot(path=str(out/'按学科分别导入.png'))
            p.set_viewport_size(dict(width=1310,height=1000))
            click('开始导入')
            expect(p.locator('h1')).to_have_text('我的题库')
            expect(p.locator('.fileEntry').filter(has_text='待核对')).to_have_count(4,timeout=12000)
            expect(p.locator('.subjectPractice')).to_have_count(3)
            software=p.locator('.subjectPractice[data-subject="软件工程"]')
            expect(software).to_contain_text('3 题')
            expect(p.locator('.subjectPractice[data-subject="计算机网络"]')).to_contain_text('1 题')
            with app.db() as c:
                b=app.subject_library(c)
                assert b and b!=normal and not app.listing(c,normal)
                assert len(app.listing(c,b))==5
            for op in [dict(act='merge',b=b,dest=normal),dict(act='merge',b=normal,dest=b),dict(act='delete',b=b)]:
                assert client.post('/api/bank',json=op,headers=headers).status_code==400
            p.reload()
            expect(software).to_contain_text('3 题')
            p.screenshot(path=str(out/'学科卡片.png'))
            software.click()
            expect(p.locator('.numbers button')).to_have_count(3)
            assert p.evaluate('current.q.subject')=='软件工程'
            p.locator('input[value="正确"]').check()
            click('返回上一页')
            expect(p.locator('h1')).to_have_text('我的题库')
            software.click()
            expect(p.locator('input[value="正确"]')).to_be_checked()
            click('回到首页')
            expect(p.locator('h1')).to_have_text('学习概览')
            expect(p.locator('.pageNavigation')).to_have_count(0)
            click('我的题库')
            software.click()
            expect(p.locator('input[value="正确"]')).to_be_checked()
            click('返回上一页')
            p.locator('.link[data-subject="软件工程"]').click()
            expect(p.locator('.qrow')).to_have_count(3)
            click('管理')
            expect(p.locator('#modal h2')).to_have_text('管理学科')
            expect(p.locator('.bankDanger')).to_have_count(0)
            p.keyboard.press('Escape')
            p.fill('#search','测试')
            p.press('#search','Enter')
            expect(p.locator('.qrow')).to_have_count(1)
            p.locator('.qrow').first.get_by_role('button',name='练习',exact=True).click()
            expect(p.locator('.stem')).to_contain_text('软件测试')
            click('返回上一页')
            expect(p.locator('#search')).to_have_value('测试')
            expect(p.locator('.qrow')).to_have_count(1)
            click('添加资料')
            expect(p.locator('#toSubjects')).to_have_attribute('aria-pressed','true')
            p.set_input_files('#uploads',[txt('新资料','高内聚低耦合是设计目标。'),files[0]])
            p.locator('.courseInput').first.fill('软件工程')
            click('开始导入')
            expect(software).to_contain_text('4 题')
            expect(p.locator('.fileEntry')).to_have_count(5)
            software.click()
            expect(p.locator('.numbers button')).to_have_count(4)
            click('返回上一页')
            expect(software).to_contain_text('4 题')
            p.set_viewport_size(dict(width=375,height=740))
            p.evaluate("document.documentElement.dataset.theme='dark'")
            assert p.evaluate('document.body.scrollWidth<=innerWidth+1')
            p.screenshot(path=str(out/'小屏夜间.png'))
            click('导入资料')
            click('按学科分别导入')
            assert p.locator('#modal').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
            assert not errors,errors
            browser.close()
        app.init()
        with app.db() as c:
            assert app.subject_library(c)==b
            assert len(app.listing(c,b))==6
            assert not c.execute('pragma foreign_key_check').fetchall()
        print('PASS standalone cards, mixed template, repeated batch, isolation, filters, draft, Back/Home, narrow/dark and restart')
    finally:
        srv.shutdown()
        srv.server_close()
        logging.shutdown()
