from pathlib import Path
import sys,os,threading,logging,io,tempfile,base64
from contextlib import ExitStack
import pymupdf as fitz
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
out=root/'dist'/'待核对演示'
out.mkdir(parents=True,exist_ok=True)
w,h=1200,900
W,H=480,224
question='1. 请按从上到下的顺序画出软件的三层架构图。'
choice='2. 计算机中负责执行指令的部件是（ ）。\nA. 显示器\nB. 键盘\nC. 鼠标\nD. 中央处理器'
def quiz(folder):
    pdf=fitz.open()
    for index,title in enumerate([question,choice]):
        pg=pdf.new_page(width=W,height=H)
        pg.insert_font(fontname='msyh',fontfile='C:/Windows/Fonts/msyh.ttc')
        def text(x,y,s,sz=15,clr=(.1,.17,.28)):
            pg.insert_text((x,y),s,fontsize=sz,fontname='msyh',color=clr)
        pg.draw_rect((1,1,W-1,H-1),color=(.83,.88,.95),width=1)
        text(16,26,title.splitlines()[0],16)
        if not index:
            text(16,54,'参考答案',13,(.1,.36,.76))
            for i,s in enumerate(['表示层','业务层','数据层']):
                y=65+53*i
                pg.draw_rect((114,y,366,y+34),color=(.32,.56,.89),fill=(.92,.96,1),width=1.4)
                text(216,y+23,s,16,(.08,.25,.53))
                if i<2:
                    pg.draw_line((240,y+34),(240,y+51),color=(.14,.28,.49),width=1.5)
                    pg.draw_polyline([(235,y+45),(240,y+51),(245,y+45)],color=(.14,.28,.49),width=1.5)
        else:
            for i,line in enumerate(title.splitlines()[1:]):text(32,56+27*i,line)
            pg.draw_rect((15,158,465,206),fill=(.92,.97,.94),color=None)
            text(28,188,'标准答案：D',18,(.02,.35,.23))
    pdf.subset_fonts()
    pdf.save(folder/'review.pdf',garbage=4,deflate=True)
    pdf.close()
with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
    os.environ.update(STUDY_DATA=folder,PYTHON_DOTENV_DISABLED='1',PORT='0',LOCALAPPDATA=folder,STUDY_DEBUG='0')
    stack.callback(logging.shutdown)
    import app,engine
    app.timer=lambda:None
    engine.current={}
    quiz(Path(folder))
    with app.db(True) as c:
        b=app.put(c,'banks',name='期末复习')
        f=app.put(c,'files',b=b,name='计算机复习题.pdf',path='review.pdf',subject='计算机基础',state='待核对',report=app.dump(dict(detected=2,numbered=2,issues=[],keys=[])))
        for i,(body,ty,raw) in enumerate([(question,9,question+'\n\n参考答案见下方原图。'),(choice,0,choice+'\n\n标准答案：D')],1):
            app.put(c,'pages',f=f,p=i,txt=raw,mode='PDF 文本')
            q=dict(num=str(i),body=body,page=i,file=f,type=app.TYPES[ty],topic='',chapter='',review=True,status='暂无标准答案',source=None,answer='',analysis='',candidates=[])
            app.put(c,'questions',b=b,f=f,data=app.dump(q))
        run=app.newrun(c,dict(mode='顺序全量',subject='计算机基础',b=b))['r']
    from PIL import Image
    client=app.app.test_client()
    def region(rect,**kw):
        return client.post('/api/region-text',json=dict(f=f,p=2,rect=rect,**kw),headers={'X-Study':'1'})
    def fake_vision(task,content,pictures):
        assert len(pictures)==1
        with Image.open(io.BytesIO(base64.b64decode(pictures[0].split(',')[1]))) as im:
            assert im.size==(240,112),im.size
        return {'text':'标准答案：D'}
    engine.ask=fake_vision
    assert region([.8,.4,.3,.2],cloud=True).status_code==400
    assert region([0,.25,.25,.5],cloud=True).json==dict(text='D')
    assert region([.77,.76,.9,.85]).json==dict(needs_vision=True)
    assert region([0,0,1,False]).status_code==400
    assert region([.04,.72,.36,.91]).json==dict(text='D')
    with fitz.open(Path(folder)/'review.pdf') as doc:
        doc[1].set_rotation(90)
        doc.save(Path(folder)/'rotated.pdf')
    assert app.documents.region_text(Path(folder)/'rotated.pdf',2,[.09,.04,.28,.36]).endswith('D')
    http=app.open_server()
    worker=threading.Thread(target=http.run,daemon=True)
    worker.start()
    stack.callback(worker.join,3)
    stack.callback(http.trigger.pull_trigger,http.close)
    stack.callback(http.task_dispatcher.shutdown)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        p=browser.new_page(viewport=dict(width=w,height=h))
        p.set_default_timeout(4200)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.route('**/api/update',lambda r:r.fulfill(json=dict(repo='',pending=False)))
        url='http://127.0.0.1:'+str(http.effective_port)+'/#'
        def button(key):return p.get_by_role('button',name=key,exact=True).first
        def page_ready():
            p.wait_for_function("()=>document.querySelector('.frame img')?.naturalWidth>0")
            p.wait_for_timeout(150)
        def obs(name):p.screenshot(path=str(out/(name+'.png')))
        def click(key):button(key).click()
        p.goto(url+'report/1')
        expect(button('核对')).to_be_visible()
        p.wait_for_timeout(200)

        p.goto(url+'practice/'+str(run))
        expect(p.locator('#board')).to_be_visible()
        p.locator('.reviewStatus').click()
        page_ready()
        fr=p.locator('.frame').bounding_box()
        def move(x,y):p.mouse.move(fr['x']+fr['width']*x/W,fr['y']+fr['height']*y/H,steps=8)
        move(100,57)
        p.mouse.down()
        move(380,215)
        p.mouse.up()
        click('框选答案图')
        expect(p.locator('#acrop')).to_have_text('已附加原图选区')
        click('保存并返回做题')
        expect(p.locator('#modal')).not_to_be_visible()
        expect(button('待核对')).to_be_visible()
        p.reload()
        click('查看答案')
        expect(p.locator('#work .feedback img')).to_be_visible()
        print('PASS practice, save and return, reload and reveal')
        click('下一题')
        expect(p.locator('.option')).to_have_count(4)
        p.locator('.reviewStatus').click()
        page_ready()
        fr=p.locator('.frame').bounding_box()
        move(17,158)
        p.mouse.down()
        move(155,205)
        p.mouse.up()
        click('框选答案图')
        expect(p.locator('#acrop')).to_have_text('已附加原图选区')
        click('框选提取文字')
        p.locator('#decision .primary').click()
        expect(p.locator('#ans')).to_have_value('D')
        expect(p.locator('#acrop')).to_have_text('')
        obs('框选提取文字')
        click('保存并返回做题')
        expect(p.locator('#modal')).not_to_be_visible()
        expect(button('待核对')).to_be_visible()
        p.locator('input[name=pick][value=D]').check()
        click('提交答案')
        expect(p.locator('.verdict')).to_have_text('回答正确')
        expect(p.locator('.feedback img')).to_have_count(0)
        print('PASS PDF region, crop replaced with text, choice grade',p.locator('.verdict').inner_text())
        # An image with no text layer must not leave the machine without consent.
        engine.current=dict(model='模拟视觉模型',vision=True)
        sent=[]
        started,release=threading.Event(),threading.Event()
        def delayed_ocr(task,content,pictures):
            sent.append(pictures)
            started.set()
            assert release.wait(5)
            return dict(text='D')
        engine.ask=delayed_ocr
        p.goto(url+'report/1')
        expect(button('核对')).to_be_visible()
        p.evaluate('edit(2)')
        page_ready()
        fr=p.locator('.frame').bounding_box()
        move(300,164)
        p.mouse.down()
        move(440,195)
        p.mouse.up()
        click('框选提取文字')
        p.locator('#decision button[type=button]').click()
        expect(p.locator('#regionStatus')).to_contain_text('未发送图片')
        assert not sent
        click('框选提取文字')
        p.locator('#decision .primary').click()
        expect(p.locator('#regionStatus')).to_contain_text('云端正在识别')
        assert started.wait(3)
        p.fill('#ans','B')
        release.set()
        expect(p.locator('#regionStatus')).to_contain_text('已保留修改')
        expect(p.locator('#ans')).to_have_value('B')
        assert len(sent)==len(sent[0])==1
        with Image.open(io.BytesIO(base64.b64decode(sent[0][0].split(',')[1]))) as im:
            assert abs(im.width-280)<=3 and abs(im.height-62)<=3,im.size
        print('PASS cancel without upload, consent, cropped image only, stale result discarded')
        assert not errors,errors
        browser.close()
