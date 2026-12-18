"""Scoped deletion and reparse checks. No user files or network providers."""
import logging,os,sys,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as temp:
    os.environ.update(STUDY_DATA=temp,PYTHON_DOTENV_DISABLED='1',LOCALAPPDATA=temp)
    import app
    app.engine.current={}
    raw=app.documents.template_file('xlsx',[
        dict(题型='判断题',学科='软件工程',题干='需求分析属于软件开发过程。',标准答案='正确'),
        dict(题型='判断题',学科='软件工程',题干='测试能证明软件没有缺陷。',标准答案='错误'),
        dict(题型='简答题',学科='软件工程',题干='什么是可维护性？',标准答案='对软件进行修改的难易程度。'),
        dict(题型='判断题',学科='计算机网络',题干='交换机是网络设备。',标准答案='正确'),
        dict(题型='简答题',学科='计算机网络',题干='说明路由器的作用。',标准答案='转发数据。')])
    ids=[]
    for label in ('期末复习资料','另一题库'):
        with app.db(True) as c:
            bank=app.put(c,'banks',name=label,time=1)
            path=Path(temp)/f'file{bank}.xlsx'
            path.write_bytes(raw)
            fid=app.put(c,'files',b=bank,path=path.name,name=label+'.xlsx',state='排队中')
        app.import_file(fid)
        with app.db() as c:
            qs=app.listing(c,bank)
            assert len(qs)==5
            ids.extend(r['id'] for r in qs)
    with app.db(True) as c:
        run=app.put(c,'runs',mode='收藏题目',pos=3,subject='*',started=1,deadline=0)
        for i,q in enumerate(ids[:6]):
            app.put(c,'items',r=run,n=i,q=q,draft=app.dump('正确'),seen=1,at=i+2,result=app.dump(dict(score=100)))
        app.put(c,'prior_attempts',r=run,q=ids[0],at=1,draft=app.dump('错误'),result=app.dump(dict(score=0)))
        only=app.put(c,'runs',mode='单题练习',subject='软件工程',b=1,started=1,deadline=0)
        app.put(c,'items',r=only,n=0,q=ids[0])
        exam=app.put(c,'runs',mode='模拟考试',subject='软件工程',b=1,started=1,deadline=int(time.time())+2000)
        app.put(c,'items',r=exam,n=0,q=ids[2])
    client=app.app.test_client()
    def call(expected=200,**params):
        result=client.post('/api/delete-questions',json={'action':'preview',**params},headers={'X-Study':'1'})
        assert result.status_code==expected,result.json
        return result.json
    scope=dict(b=1,kind='type',subject='软件工程',type='判断题')
    call(400,b=1,kind='subject',subject='*')
    call(400,b=1,kind='type',subject='软件工程')
    call(400,b=1,kind='question',subject='软件工程',type='判断题',id=ids[5])
    for invalid in ([],[ids[0],ids[0]],[ids[0],ids[5]],[False],[ids[0],9999]):
        call(400,b=1,kind='selected',ids=invalid)
    call(400,b=1,kind='selected',ids=[ids[2]])
    assert '模拟考试' in call(400,b=1,kind='subject',subject='软件工程')['error']
    previous=call(**scope)
    assert previous['count']==2 and previous['attempts']==3
    with app.db(True) as c:
        c.execute('delete from runs where id=?',(exam,))
        c.execute('update questions set subject_override=? where id=?',('跨学科',ids[1]))
    call(400,**scope,action='delete',token=previous['token'])
    with app.db(True) as c:
        assert len(app.listing(c,1))==5
        c.execute("update questions set subject_override='' where id=?",(ids[1],))
    out=root/'dist'/'题库管理演示'
    out.mkdir(parents=True,exist_ok=True)
    srv=make_server('127.0.0.1',0,app.app,threaded=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1320,height=920))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            p.set_default_timeout(5000)
            p.goto(f'http://127.0.0.1:{srv.server_port}/#bank/1')
            def manage():p.get_by_role('button',name='管理',exact=True).click()
            def check_rows(n):expect(p.locator('.qrow')).to_have_count(n)
            manage()
            expect(p.locator('#previewDeletion')).to_be_disabled()
            p.select_option('#deleteSubject','软件工程')
            expect(p.locator('#previewDeletion')).to_be_disabled()
            p.select_option('#deleteType','判断题')
            expect(p.locator('#deleteCount')).to_contain_text('2 道题')
            p.locator('#modal').screenshot(path=str(out/'按学科或题型删除.png'))
            p.click('#previewDeletion')
            expect(p.locator('#confirmDeletion')).to_have_text('确认删除 2 题')
            expect(p.locator('#modal')).to_contain_text('3 条作答记录')
            p.locator('#modal').screenshot(path=str(out/'删除确认.png'))
            p.click('#cancelDeletion')
            expect(p.locator('#deleteType')).to_have_value('判断题')
            check_rows(5)
            p.click('#previewDeletion')
            p.click('#confirmDeletion')
            check_rows(3)
            with app.db() as c:
                assert not c.execute('select 1 from runs where id=?',(only,)).fetchone()
                assert app.get(c,'runs',run)['pos']==1
                assert list(map(tuple,c.execute('select n,q from items where r=? order by n',(run,))))==list(enumerate(ids[2:6]))
                assert not c.execute('select 1 from prior_attempts').fetchone()
            p.locator('.qrow').filter(has_text='路由器').locator('.deleteQuestion').click()
            expect(p.locator('#modal')).to_contain_text('路由器')
            expect(p.locator('#confirmDeletion')).to_have_text('确认删除 1 题')
            p.click('#confirmDeletion')
            check_rows(2)
            p.reload()
            check_rows(2)
            manage()
            p.select_option('#deleteSubject','软件工程')
            p.select_option('#deleteType','*')
            p.click('#previewDeletion')
            expect(p.locator('#modal')).to_contain_text('整门学科')
            p.set_viewport_size(dict(width=375,height=712))
            p.evaluate("document.documentElement.dataset.theme='dark'")
            assert p.locator('#modal').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
            p.click('#confirmDeletion')
            check_rows(1)
            expect(p.locator('.qrow')).to_contain_text('交换机')
            assert not errors,errors
            browser.close()
        app.reparse_file(1)
        with app.db() as c:
            assert [q['id'] for q in app.listing(c,1)]==[ids[3]]
            assert len(app.listing(c,2))==5
            assert app.get(c,'runs',run)['pos']==0
            assert list(map(tuple,c.execute('select q,draft from items where r=? order by n',(run,))))==[(i,app.dump('正确')) for i in (ids[3],ids[5])]
            assert not c.execute('pragma foreign_key_check').fetchall()
            assert app.load(app.get(c,'files',1)['report'])['deleted_count']==4
            assert (Path(temp)/'file1.xlsx').read_bytes()==raw
        print('PASS subject/type/question, cancel, stale preview, active exam, mixed run position, records, reparse, source isolation, mobile')
        def post(op,expected=200,**params):
            result=client.post('/api/'+op,json=params,headers={'X-Study':'1'})
            assert result.status_code==expected,result.json
            return result.json
        def ordered(run):
            with app.db() as c:return [q for q, in c.execute('select q from items where r=? order by n',(run,))]
        # Restore three independently deleted scopes, including a compacted mixed run.
        for t in post('state')['trash']:post('restore-deletion',id=t['id'])
        assert ordered(run)==ids[:6] and ordered(only)==[ids[0]]
        with app.db(True) as c:
            assert app.load(app.get(c,'files',1)['report'])['deleted_count']==0
            assert c.execute('select count(*) from prior_attempts').fetchone()[0]==1
            c.execute('update questions set fav=1,focus=1 where id=?',(ids[0],))
            for i in range(25):
                q=app.load(app.get(c,'questions',ids[1])['data'])
                q.update(body=f'第 {i+6} 题：系统测试是否需要覆盖异常情况？',num=str(i+6))
                app.put(c,'questions',b=1,f=1,data=app.dump(q))
        original=post('state')
        full=[x['id'] for x in original['questions'] if x['b']==1]
        selected={full[0],full[2],full[25]}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1280,height=850))
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            p.set_default_timeout(6000)
            p.goto(f'http://127.0.0.1:{srv.server_port}/#bank/1')
            def click(label):p.get_by_role('button',name=label,exact=True).click()
            manage()
            expect(p.locator('.bankDanger button')).to_be_hidden()
            click('批量选择题目')
            p.check('#checkPage')
            expect(p.locator('#selectionTotal')).to_have_text('已选 25 题')
            p.uncheck('#checkPage')
            expect(p.locator('#deleteSelected')).to_be_disabled()
            boxes=p.locator('#questions .questionCheck')
            for i in (0,1,2):boxes.nth(i).check()
            click('查看已选')
            p.locator('.batchReview .questionCheck').nth(1).uncheck()
            click('完成')
            expect(p.locator('#selectionTotal')).to_have_text('已选 2 题')
            p.select_option('#type','简答题')
            expect(p.locator('#selectionTotal')).to_contain_text('本页外 1 题')
            p.select_option('#type','')
            p.locator('#questions').scroll_into_view_if_needed()
            p.evaluate("document.querySelector('#questions').scrollIntoView()")
            p.screenshot(path=str(out/'批量选择.png'))
            click('下一页')
            boxes.first.check()
            expect(p.locator('#selectionTotal')).to_have_text('已选 3 题 · 本页外 2 题')
            click('删除所选')
            expect(p.locator('.deleteSamples>div')).to_have_count(3)
            p.locator('#modal').screenshot(path=str(out/'多选确认.png'))
            click('取消')
            expect(boxes.first).to_be_checked()
            click('删除所选')
            click('确认删除 3 题')
            expect(p.locator('#undoNotice')).to_contain_text('3 道题已移入回收站')
            p.locator('#undoNotice').screenshot(path=str(out/'撤销.png'))
            assert {q['id'] for q in post('state')['questions']}=={q['id'] for q in original['questions']}-selected
            with app.db(True) as c:
                c.execute("update items set draft=? where r=? and q=?",(app.dump('新作答'),run,ids[1]))
                app.put(c,'prior_attempts',r=run,q=ids[1],at=9,draft=app.dump('错误'),result=app.dump(dict(score=0)))
                extra=app.put(c,'banks',name='新导入的题库',time=15)
            click('撤销')
            expect(p.locator('#undoNotice')).to_be_hidden()
            assert ordered(run)==ids[:6]
            with app.db() as c:
                assert app.get(c,'questions',ids[0])['fav']==app.get(c,'questions',ids[0])['focus']==1
                assert c.execute('select draft from items where r=? and q=?',(run,ids[1])).fetchone()[0]==app.dump('新作答')
                assert c.execute('select count(*) from prior_attempts').fetchone()[0]==2
                assert app.get(c,'banks',extra)['name']=='新导入的题库'
            manage()
            p.click('.bankDanger summary')
            p.once('dialog',lambda d:d.accept())
            click('删除整个题库')
            expect(p.locator('main .openTrash')).to_contain_text('回收站 · 1')
            assert ordered(run)==[ids[5]]
            app.init()
            p.reload()
            p.click('.openTrash')
            expect(p.locator('.trashEntry')).to_contain_text('整个题库 · 30 题')
            p.locator('#modal').screenshot(path=str(out/'回收站.png'))
            p.once('dialog',lambda d:d.dismiss())
            click('彻底删除')
            click('恢复')
            expect(p.locator('#modal')).to_be_hidden()
            assert not errors,errors
            browser.close()
        assert ordered(run)==ids[:6] and len(post('state')['questions'])==35
        assert (Path(temp)/'file1.xlsx').read_bytes()==raw
        assert not post('state')['trash']
        print('PASS cross-page mixed selection, cancel, exact undo with later edits, flags, bank restore after reload')
        sel=dict(b=1,kind='selected',ids=[ids[0]])
        one=call(**sel,action='delete',token=call(**sel)['token'])['trashId']
        doc=post('delete-file',f=1)['trashId']
        post('restore-deletion',400,id=one)
        post('purge-deletion',400,id=doc,permanent=True)
        whole=post('bank',b=1,act='delete')['trashId']
        post('restore-deletion',400,id=doc)
        post('purge-deletion',400,id=whole,permanent=True)
        for token in (whole,doc,one):post('restore-deletion',id=token)
        assert ordered(run)==ids[:6]
        post('restore-deletion',400,id=one)
        with app.db(True) as c:
            sample=Path(temp)/('a'*32+'.xlsx')
            sample.write_bytes(raw)
            c.execute('update files set path=? where id=2',(sample.name,))
        discard=post('delete-file',f=2)['trashId']
        post('purge-deletion',400,id=discard)
        assert sample.exists()
        post('purge-deletion',id=discard,permanent=True)
        assert not sample.exists() and (Path(temp)/'file1.xlsx').exists()
        with app.db() as c:assert not c.execute('pragma foreign_key_check').fetchall()
        print('PASS nested file/bank undo, blocked premature purge, stale ID, scoped permanent cleanup')
    finally:
        srv.shutdown()
        srv.server_close()
        logging.shutdown()
