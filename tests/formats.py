import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from documents import pages
from extract import parse
import docx,pptx,xlwt,openpyxl,pymupdf as pdf
from PIL import Image,ImageFont,ImageDraw
from win32com.client import DispatchEx

def generate(root):
    lines=['一、判断题','1. 太阳从东方升起。','答案：正确']
    text='\n'.join(lines)
    (root/'sample.txt').write_text(text,encoding='utf8')
    d=docx.Document()
    for l in lines:d.add_paragraph(l)
    d.save(root/'sample.docx')
    ppt=pptx.Presentation()
    s=ppt.slides.add_slide(ppt.slide_layouts[6])
    s.shapes.add_textbox(*map(pptx.util.Inches,[1,1,8,5])).text=text
    ppt.save(str(root/'sample.pptx'))
    x=xlwt.Workbook()
    ws=x.add_sheet('题目')
    y=openpyxl.Workbook()
    for i,l in enumerate(lines):
        ws.write(i,0,l)
        y.active.append([l])
    x.save(str(root/'sample.xls'))
    y.save(root/'sample.xlsx')
    im=Image.new('RGB',(1100,410),'white')
    draw=ImageDraw.Draw(im)
    for i,l in enumerate(lines):draw.text((60,i*112+20),l,font=ImageFont.truetype('msyh.ttc',55),fill='black')
    for ext in ('png','jpg','jpeg','pdf'):im.save(root/('scan.'+ext))
    doc=pdf.open()
    for t in ['一、单项选择题\n3. 选择正确选项？\nA. 甲\nB. 乙','参考答案\n3. B']:
        doc.new_page().insert_text((50,70),t,fontname='china-s',fontsize=15)
    doc.save(root/'text.pdf')
    doc.close()
    for word in [True,False]:
        ext='doc' if word else 'ppt'
        app=DispatchEx('Word.Application' if word else 'PowerPoint.Application')
        try:
            doc=app.Documents.Open(str(root/(f'sample.{ext}x')),Visible=False,AddToRecentFiles=False) if word else app.Presentations.Open(str(root/'sample.pptx'),WithWindow=False)
            doc.SaveAs(str(root/('sample.'+ext)),0 if word else 1)
            doc.Close()
        finally:
            if word or app.Presentations.Count==0:app.Quit()

if __name__=='__main__':
    root=Path('tests/fixtures').resolve()
    root.mkdir(exist_ok=True)
    generate(root)
    for f in list(root.iterdir()):
        print(f.name,flush=True)
        rows=list(pages(f))
        print(rows)
        r=parse(rows,1)
        print(len(r['questions']),[q['type'] for q in r['questions']],r['keys'],r['issues'])

