import sys,subprocess,re,io,threading
from pathlib import Path
from engine import ocr,CloudError
import pymupdf as fitz
from PIL import Image,ImageOps

FORMATS='pdf doc docx txt jpg jpeg png ppt pptx xls xlsx'.split()
pdf_lock=threading.Lock()

def preview(path,num):
    if path.suffix in ('.jpg','.jpeg','.png'):
        return ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    with pdf_lock,fitz.open(path.with_suffix('.pdf')) as doc:
        page=doc[num-1]
        pix=page.get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csRGB,alpha=False)
        return Image.frombytes("RGB",(pix.width,pix.height),pix.samples)

def pdf_page(doc,index):
    page=doc[index]
    txt=page.get_text(sort=True)
    images=page.get_image_info()
    if not txt.strip() or (len(txt.strip())<30 and any(fitz.Rect(i['bbox']).get_area()>.45*page.rect.get_area() for i in images)):
        return txt,'OCR'
    return txt,'图文' if images or page.get_drawings() else '文字'

def sheet(rows):
    rows=[[str(c if c is not None else '') for c in row] for row in rows]
    if not rows:return ''
    if any(x.strip() in ('题目','题干','问题') for x in rows[0]):
        labels=rows.pop(0)
        out=[]
        for n,row in enumerate(rows,1):
            pairs=dict(zip(labels,row))
            number=pairs.get('题号') or pairs.get('序号') or str(n)
            body=next((pairs[x] for x in ('题目','题干','问题') if x in pairs),'')
            if body:out.append(re.sub(r'\.0$','',number)+'. '+body)
            for label,value in pairs.items():
                if value and label not in ('题号','序号','题目','题干','问题'):
                    out.append(re.sub(r'^选项([A-Z])$',r'\1',label)+'：'+value)
        return '\n'.join(out)
    return '\n'.join('\t'.join(row) for row in rows)

def pages(path):
    ext=path.suffix[1:]
    if ext=='txt':
        data=path.read_bytes()
        for enc in ('utf-8-sig','utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'gb18030','gb18030'):
            try:
                content=data.decode(enc)
                break
            except UnicodeError: continue
        else: raise ValueError('请将文本保存为 UTF-8')
        for part in content.replace('\r\n','\n').split('\f'):yield part,'文本'
    elif ext in ('jpg','jpeg','png'):
        yield ocr(preview(path,1)),'OCR'
    elif ext=='xlsx':
        import openpyxl
        book=openpyxl.load_workbook(path,data_only=False)
        for ws in book:
            yield sheet(ws.values),'工作表 '+ws.title
        book.close()
    elif ext=='xls':
        import xlrd
        book=xlrd.open_workbook(str(path))
        for s in book.sheets():yield sheet(s.row_values(i) for i in range(s.nrows)),'工作表 '+s.name
    else:
        if ext!='pdf' and not path.with_suffix('.pdf').is_file():
            try:
                subprocess.run([sys.executable,'office.py',str(path.resolve()),str(path.with_suffix('.pdf').resolve())],
                    check=True,timeout=100,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            except Exception:
                if ext=='docx':
                    import docx
                    d=docx.Document(path)
                    yield '\n'.join(t.text if hasattr(t,'text') else sheet([[c.text for c in r.cells] for r in t.rows]) for t in d.iter_inner_content()),'Word 文本回退 · 无物理页码'
                    return
                if ext=='pptx':
                    from pptx import Presentation
                    for slide in Presentation(path).slides:
                        yield '\n'.join(getattr(s,'text','') for s in slide.shapes),'幻灯片文本回退'
                    return
                raise
        # Serialize native PDF calls with previews, never network OCR or DB writes.
        with pdf_lock:
            doc=fitz.open(path.with_suffix('.pdf'))
            count=len(doc)
        try:
            for index in range(count):
                txt=''
                try:
                    with pdf_lock:txt,mode=pdf_page(doc,index)
                    if mode=='OCR':txt=ocr(preview(path,index+1)) or txt
                    yield txt,mode
                except CloudError as e:yield txt or '',"识别失败 · "+str(e)
                except Exception as e:yield '',"读取失败 "+type(e).__name__
        finally:
            with pdf_lock:doc.close()

