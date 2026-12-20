"""Read answers from uploaded material without grading or revealing exam answers."""
import os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine
    app.timer=lambda:None
    engine.current={}
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习')
        def material(name,subject,txt):
            f=app.put(c,'files',b=b,name=name,path=name,subject=subject,state='已核对',checked=1)
            app.put(c,'pages',f=f,p=1,txt=txt,mode='文本')
            return f
        f=material('软件工程.txt','软件工程','选择题\nA. 需求分析\nB. 编码\n答案：A')
        a=material('参考答案.txt','软件工程','概要设计与详细设计')
        m=material('数学.txt','数学','1+1=2。正确')
        def add(file,ty,body,answer,method='同题标注',af=None,**attrs):
            source=dict(file=af or file,page=1,answer=answer,method=method)
            q=dict(file=file,body=body,page=1,num='1',chapter='第一章',topic='基础',type=ty,
                answer=answer,analysis='',source=source,status='已确认',review=False,candidates=[])
            q.update(attrs)
            return app.put(c,'questions',b=b,f=file,data=app.dump(q))
        first=add(f,app.TYPES[0],'软件开发首先应明确什么？\nA. 需求分析\nB. 编码','A',analysis='先明确需求，再进行设计与编码。')
        add(f,'简答题','软件设计分为哪两个阶段？','概要设计与详细设计','人工核对原文',af=a)
        add(f,'填空题','原文暂缺','',source=None,status='暂无标准答案')
        add(f,'填空题','待核对','候选',status='答案待确认')
        add(f,'填空题','自动出题','生成内容','知识点出题',generated=True)
        add(f,'填空题','自定义内容','补录','自定义修改')
        math=add(m,'判断题','1+1=2。','正确')
        opts=dict(b=b,subject='软件工程',mode='背题模式')
        assert len(app.practice_scope(c,opts)[3])==2
        assert len(app.practice_scope(c,dict(opts,subject='*'))[3])==3
        try:app.newrun(c,dict(opts,type='填空题'))
        except ValueError:pass
        else:raise AssertionError('unconfirmed answer')
        regular=app.newrun(c,dict(opts,mode='顺序全量'))['r']
        exam=app.newrun(c,dict(opts,mode='模拟考试',count=1,minutes=20))['r']
    assert not app.session(dict(r=regular))['ref']
    assert not app.session(dict(r=exam,op='reveal',mode='背题模式'))['ref']
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    with sync_playwright() as pw:
        br=pw.chromium.launch(channel='chrome',headless=True)
        page=br.new_page(viewport={'width':1320,'height':880})
        page.set_default_timeout(4500)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False,version='1.3.9')))
        page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>window.copied=t}})")
        page.goto('http://127.0.0.1:'+str(server.effective_port))
        def click(label):page.get_by_role('button',name=label,exact=True).first.click()
        click('背题模式')
        expect(page.locator('#runSubject option[value="软件工程"]')).to_have_text('软件工程 · 可背 2 / 6 题')
        page.select_option('#runSubject','软件工程')
        expect(page.locator('#rangeInfo')).to_contain_text('可背 2 / 6')
        page.select_option('#ty','填空题')
        expect(page.locator('#rangeInfo')).to_contain_text('可背 0 / 4')
        expect(page.locator('#startAction')).to_have_text('清除筛选')
        click('清除筛选')
        click('开始背题')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('A')
        expect(page.locator('.correctOption')).to_contain_text('需求分析')
        expect(page.locator('#memoryAnswer')).to_contain_text('先明确需求')
        expect(page.locator('#answers')).to_have_count(0)
        expect(page.locator('.numbers button')).to_have_count(2)
        run=page.evaluate('current.run.id')
        for op in ('draft','submit','reveal','finish'):
            try:app.session(dict(r=run,op=op,value='A'))
            except ValueError:pass
            else:raise AssertionError(op)
        page.screenshot(path=str(root/'tests/memory.png'))
        expect(page.locator('.typePill')).to_have_text(['全部题型 2',app.TYPES[0]+' 1','简答题 1'])
        click('简答题 1')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('概要设计与详细设计')
        expect(page.locator('.numbers button')).to_have_count(1)
        expect(page.locator('#count')).to_contain_text('已看 1 / 1')
        page.reload()
        expect(page.locator('.typePill.selected')).to_have_text('简答题 1')
        click('全部题型 2')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('A')
        expect(page.locator('#count')).to_contain_text('已看 2 / 2')
        assert page.evaluate('current.run.id')==run
        click('收藏')
        expect(page.locator('[data-mark=fav]')).to_have_attribute('aria-pressed','true')
        click('收起答案')
        expect(page.locator('#memoryAnswer')).to_be_hidden()
        expect(page.locator('.copyAnswer')).to_be_hidden()
        click('修改答案')
        expect(page.locator('#customAns')).to_have_value('A')
        page.fill('#customAns','B')
        click('取消')
        click('修改答案')
        expect(page.locator('#customAns')).to_have_value('A')
        page.fill('#customAns','  ')
        click('保存答案')
        expect(page.locator('#modalMsg')).to_contain_text('请填写标准答案')
        page.fill('#customAns','B')
        page.fill('#customExplain','修改后的解析')
        click('保存答案')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('B')
        expect(page.locator('.correctOption')).to_contain_text('编码')
        expect(page.locator('.memoryAnswer')).to_contain_text('已修改')
        expect(page.locator('#memoryAnswer')).to_contain_text('修改后的解析')
        click('修改答案')
        expect(page.locator('#customAns')).to_have_value('B')
        page.fill('#customExplain','再次修改解析')
        click('保存答案')
        expect(page.locator('#memoryAnswer')).to_contain_text('再次修改解析')
        click('软件工程.txt · 第 1 页')
        expect(page.locator('dialog mark')).to_have_text('A')
        page.keyboard.press('Escape')
        page.reload()
        expect(page.locator('#memoryAnswer pre').first).to_have_text('B')
        page.keyboard.press('ArrowRight')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('概要设计与详细设计')
        expect(page.locator('#count')).to_contain_text('已看 2 / 2')
        click('参考答案.txt · 第 1 页')
        expect(page.locator('dialog mark')).to_have_text('概要设计与详细设计')
        page.keyboard.press('Escape')
        click('返回题库')
        expect(page.locator('.courseCard.chosen')).to_contain_text('软件工程')
        click('返回背题')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('概要设计与详细设计')
        page.set_viewport_size({'width':390,'height':844})
        page.evaluate("document.documentElement.dataset.theme='dark'")
        page.evaluate("Promise.all(document.getAnimations().filter(a=>a instanceof CSSTransition).map(a=>a.finished.catch(()=>{})))")
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(root/'tests/memory-mobile.png'),full_page=True)
        click('修改答案')
        expect(page.locator('#customAns')).to_have_value('概要设计与详细设计')
        multiline='概要设计（总体设计）与详细设计\n  1. <API> & 约束\n  2. 实现'
        page.fill('#customAns',multiline)
        click('保存答案')
        expect(page.locator('#memoryAnswer pre').first).to_have_text(multiline)
        click('复制答案')
        expect(page.locator('.copyAnswer .lucide-check')).to_be_visible()
        assert page.evaluate('window.copied')==multiline
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        click('参考答案.txt · 第 1 页')
        expect(page.locator('dialog mark')).to_have_text('概要设计与详细设计')
        page.keyboard.press('Escape')
        click('切换学科')
        page.select_option('#runSubject','数学')
        click('开始背题')
        expect(page.locator('#memoryAnswer pre').first).to_have_text('正确')
        expect(page.locator('.numbers button')).to_have_count(1)
        click('修改答案')
        page.fill('#customAns','')
        page.set_input_files('#customImgInput',str(root/'tests/memory.png'))
        expect(page.locator('#customImgPreview img')).to_be_visible()
        click('保存答案')
        expect(page.locator('#memoryAnswer img')).to_be_visible()
        expect(page.locator('.copyAnswer')).to_have_count(0)
        page.reload()
        expect(page.locator('#memoryAnswer img')).to_be_visible()
        click('修改答案')
        click('清除答案图片')
        page.fill('#customAns','对')
        click('保存答案')
        expect(page.locator('#memoryAnswer pre')).to_have_text('对')
        expect(page.locator('#memoryAnswer img')).to_have_count(0)
        page.once('dialog',lambda dlg:dlg.accept())
        click('完成本轮')
        expect(page.locator('.courseCard.chosen')).to_contain_text('数学')
        assert not errors,errors
        br.close()
    server.close()
    with app.db() as c:
        assert not c.execute('select count(*) from items where result is not null or at is not null or draft!="null"').fetchone()[0]
        assert all(not q['attempts'] and not q['wrong'] for q in app.listing(c))
        assert app.get(c,'questions',first)['fav']
        assert app.get(c,'runs',run)['pos']==1
        assert app.load(app.get(c,'questions',math)['data'])['source']['original_answer']=='正确'
        assert len(app.practice_scope(c,opts)[3])==2
        again=app.newrun(c,opts)['r']
    assert app.session(dict(r=again))['ref']['answer']=='B'
    assert app.session(dict(r=again,n=1))['ref']['answer']==multiline
    assert not app.session(dict(r=exam))['ref']
    assert app.session(dict(r=regular,op='submit',value='B'))['result']['score']==100
    with app.db(True) as c:
        app.edit_answer(c,dict(id=first,r=again,n=0,answer='A',analysis='勘误'))
    assert app.session(dict(r=regular))['result']['score']==0
    assert app.session(dict(r=again,n=0))['ref']['letters']=='A'
    with app.db(True) as c:
        second=add(f,'简答题','第二道简答题','第二条答案')
        add(f,'判断题','不属于本章','正确',chapter='第二章')
        add(f,'填空题','不同知识点','另一个',topic='拓展')
        typed=app.newrun(c,dict(opts,chapter='第一章',topic='基础',type='简答题',shuffle_options=True))['r']
    assert app.session(dict(r=typed))['run']['memory_counts']=={app.TYPES[0]:1,'简答题':2}
    assert app.session(dict(r=typed,n=1))['q']['id']==second
    def switch(ty):return app.session(dict(r=typed,op='memory-type',type=ty))
    assert switch(app.TYPES[0])['q']['id']==first
    assert len(switch('')['nav'])==3
    assert switch('简答题')['q']['id']==second
    with app.db() as c:
        record=next(r for r in app.run_history(c) if r['id']==typed)
        assert record['pos']==1 and record['completed']==record['total']==2
    try:switch('判断题')
    except ValueError:pass
    else:raise AssertionError('chapter filter')
    assert app.session(dict(r=typed))['q']['id']==second
    with app.db(True) as c:
        legacy=app.put(c,'runs',b=b,mode=app.MEMORY_MODE,subject='软件工程',started=1,deadline=0)
        app.put(c,'items',r=legacy,n=0,q=first,seen=1)
    assert app.session(dict(r=legacy))['run']['legacy_memory']
    assert len(app.session(dict(r=legacy,op='memory-type',type='简答题'))['nav'])==2
    assert app.session(dict(r=legacy,op='memory-type',type=app.TYPES[0]))['q']['id']==first
    print('PASS source answers, subject isolation, edits, original links, reload, progress, grading, exam isolation, mobile')
