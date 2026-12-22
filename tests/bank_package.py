"""Offline round trip through separate libraries, plus real download and import UI."""
import io,json,os,sys,tempfile,logging,threading,zipfile,sqlite3
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from PIL import Image
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
headers={'X-Study':'1'}
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    os.environ.update(STUDY_DATA=str(base/'library'),LOCALAPPDATA=tmp,PYTHON_DOTENV_DISABLED='1',PORT='0')
    import app,engine,storage,grade
    engine.current={}
    app.timer=lambda:None
    def forbid(*args,**kw):raise AssertionError('AI invoked')
    engine.ask=engine.ocr=forbid
    client=app.app.test_client()
    def send(blob,action='import',name='导入测试'):
        return client.post('/upload/bank-package',headers=headers,data=dict(bank=(io.BytesIO(blob),'题库.zhixu'),name=name,action=action))
    with app.db(True) as c:
        b=app.put(c,'banks',name='复习题')
        f=app.put(c,'files',b=b,name='personal-file.png',path='personal.png',subject='工程',checked=1,state='已核对')
        im=Image.new('RGB',(120,60),'red')
        im.paste('blue',(60,0,120,60))
        im.save(app.ROOT/'personal.png')
        app.put(c,'pages',f=f,p=1,txt='private-original',mode='图像')
        for n,ty in enumerate(app.TYPES):
            ans=['B','AC','正确','测试'][n] if n<4 else '示例'
            q=dict(file=f,body='题干'+str(n),page=1,num=str(n),chapter='章节',topic='知识点',type=ty,answer=ans,
                   analysis='解析',source=dict(file=f,page=1,answer=ans,method='人工核对原文'),status='已确认',review=False,candidates=[])
            if n<2:q.update(edited_options=['甲','乙','丙'],edited_stem=q['body'])
            if n==3:q.update(body='请填写____')
            if n==9:
                q.update(body='',crop=[0,0,.5,1])
                q['source']['crop']=[.5,0,1,1]
            if n==10:
                name='a'*32+'.png'
                (app.ROOT/'answer_images').mkdir(exist_ok=True)
                im.save(app.ROOT/'answer_images'/name)
                q['source'].update(image=name,method='自定义修改')
            if n==11:
                q.update(status='答案待确认',source=None,review=True,answer='',candidates=[dict(file=f,page=1,answer='候选',analysis='理由',method='原文')])
            app.put(c,'questions',b=b,f=f,data=app.dump(q),fav=1,master=1,wrong=1,focus=1,subject_override='数学' if n==2 else '')
    url='/bank-package/'+str(b)
    response=client.get(url)
    assert response.status_code==200,response.data[:120]
    blob=response.data
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        raw=z.read('bank.json')
        assert all(v not in raw for v in [b'personal',b'private-original',b'wrong',b'fav',b'master',b'focus',b'aaaaa'])
        assert len(z.namelist())==4
        expected=json.loads(raw)['questions']
        def changed(bad):
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as temp:
                for k in z.namelist():temp.writestr(k,bad.get(k,z.read(k)))
                for k in bad.keys()-set(z.namelist()):temp.writestr(k,bad[k])
            return out.getvalue()
        for bad in [b'invalid',changed({'../../foo':b'oops'}),changed({'images/21.png':b'broken'}),changed({'bank.json':b'{}'})]:
            assert send(bad).status_code==400
        assert not (base/'foo').exists()
    assert send(blob,'preview').json['count']==12
    with app.db() as c:assert c.execute('select count(*) from banks').fetchone()[0]==1
    assert not list(app.ROOT.glob('*.zhixu'))
    sub=client.get(url,query_string={'subject':'数学'}).data
    assert send(sub,'preview').json['subjects']=={'数学':1}
    assert client.get('/export/'+str(b)).status_code==200
    # New installation with distinct IDs, no source documents.
    app.ROOT=storage.ROOT=base/'target'
    app.ROOT.mkdir()
    storage.DB=app.ROOT/'study.sqlite3'
    storage.init()
    with app.db(True) as c:
        b=app.put(c,'banks',name='复习题')
        app.put(c,'files',b=b,name='existing',path='existing.txt',subject='课程',checked=1,state='已核对')
    result=send(blob)
    assert result.status_code==200,result.data[:160]
    bank=result.json['b']
    storage.init()
    with app.db(True) as c:
        app.match(c,bank)
        rows=app.listing(c,bank)
        assert len(rows)==12 and all(not any(r[k] for k in ['fav','master','wrong','focus','attempts']) for r in rows)
        assert sum(r['has_original'] for r in rows)==11
        qs={r['type']:app.load(app.get(c,'questions',r['id'])['data']) for r in rows}
        for n,ty in enumerate(app.TYPES):
            q=qs[ty]
            assert q['answer']==expected[n]['answer'] and q['analysis']==expected[n]['analysis']
            if n<4:assert grade.grade(q,['B','AC','正确',['测试']][n])['score']==100
            if n==11:assert q['candidates'][0]['answer']=='候选' and q['status']=='答案待确认'
            if n==10:assert client.get(app.disclosed(c,q)['image']).status_code==200
            if n==9:
                for part,color in [(q,(255,0,0)),(q['source'],(0,0,255))]:
                    pic=app.documents.preview(app.ROOT/app.get(c,'files',part['file'])['path'],part['page'])
                    assert pic.size==(60,60) and pic.getpixel((0,0))[:3]==color
        r=app.newrun(c,dict(b=bank,subject='*',mode=app.MEMORY_MODE,type='画图题'))['r']
    item=app.session(dict(r=r))
    assert item['q']['image'] and item['ref']['image']
    assert send(client.get('/bank-package/'+str(bank)).data,'preview').json['images']==3
    server=app.open_server()
    threading.Thread(target=server.run,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=browser.new_page(viewport=dict(width=1280,height=830))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.set_default_timeout(5000)
            p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
            def click(label):p.get_by_role('button',name=label,exact=True).first.click()
            home=f'http://127.0.0.1:{server.effective_port}/#'
            p.goto(home+'bank/'+str(bank))
            click('导出题库包')
            with p.expect_download() as event:click('下载题库包')
            out=base/'测试.zhixu'
            event.value.save_as(out)
            assert send(out.read_bytes(),'preview').json['count']==12
            p.goto(home+'banks')
            click('导入题库包')
            p.locator('#packFile').set_input_files(out)
            expect(p.locator('#packPreview')).to_contain_text('12 道题')
            if '--screens' in sys.argv:p.locator('#modal').screenshot(path=root/'dist/pack-preview.png')
            p.set_viewport_size(dict(width=390,height=780))
            assert p.locator('#modal').evaluate('e=>e.scrollWidth<=e.clientWidth')
            p.locator('#packName').fill('同学分享')
            click('确认导入')
            expect(p.locator('h1')).to_have_text('同学分享')
            click('背题模式')
            expect(p.locator('#modal')).to_be_visible()
            assert not errors,errors
            browser.close()
    finally:
        server.close()
        logging.shutdown()
    print('PASS 12 types, subject, image isolation, validation/rollback, sessions, grading, privacy and desktop/mobile UI')
