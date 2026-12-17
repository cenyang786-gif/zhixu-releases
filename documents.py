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
    # Split only a sustained central gutter with independent question numbers
    # on both sides. A single row of two options is not a column boundary.
    blocks=[b for b in page.get_text('blocks') if b[6]==0 and b[4].strip()]
    mid=page.rect.width/2
    left=[b for b in blocks if b[2]<mid-2]
    right=[b for b in blocks if b[0]>mid+2]
    def starters(col):
        return [int(n) for b in sorted(col,key=lambda x:x[1]) for n in re.findall(r'(?m)^\s*(\d{1,4})[、.．)）](?!\d)',b[4])]
    a,b=starters(left),starters(right)
    if len(a)>=2 and len(b)>=2 and a+b==sorted(set(a+b)):
        top=min(x[1] for x in left+right)
        bottom=max(x[3] for x in left+right)
        other=[x for x in blocks if x not in left+right]
        if all(x[3]<=top or x[1]>=bottom for x in other):
            groups=([x for x in other if x[3]<=top],left,right,[x for x in other if x[1]>=bottom])
            txt='\n'.join(x[4].strip() for group in groups for x in sorted(group,key=lambda v:(v[1],v[0])))
    images=page.get_image_info()
    if not txt.strip() or (len(txt.strip())<30 and any(fitz.Rect(i['bbox']).get_area()>.45*page.rect.get_area() for i in images)):
        return txt,'OCR'
    return txt,'图文' if images or page.get_drawings() else '文字'

def sheet(rows):
    rows=[[str(c if c is not None else '') for c in row] for row in rows]
    if not rows:return ''
    def label(s):
        import unicodedata
        s=re.sub(r'\s+','',unicodedata.normalize('NFKC',s)).strip(':')
        s=re.sub(r'^(?:选项)?([a-hA-H])(?:选项)?[.、]?$',lambda m:m[1].upper(),s)
        return {'题目类型':'题型','类型':'题型','正确选项':'答案','正确答案':'答案','参考答案':'答案','标准答案':'答案','答案解析':'解析','题目':'题干','问题':'题干'}.get(s,s)
    first=next((i for i,row in enumerate(rows[:12]) if '题干' in map(label,row)),None)
    if first is not None:
        labels=list(map(label,rows[first]))
        out=[' '.join(row).strip() for row in rows[:first]]
        for n,row in enumerate(rows[first+1:],1):
            pairs={k:v.strip() for k,v in zip(labels,row) if k and v.strip()}
            body=pairs.get('题干')
            if not body or label(body)=='题干':continue
            number=pairs.get('题号') or pairs.get('序号') or str(n)
            typ=pairs.get('题型','')
            out.append(re.sub(r'\.0$','',number)+'. '+('【'+typ+'】' if typ else '')+body)
            for key in 'ABCDEFGH':
                if key in pairs:out.append(key+'：'+re.sub('^'+key+r'[.．、:：]\s*','',pairs[key]))
            for key in ['知识点','答案','解析']:
                if key in pairs:out.append(key+'：'+pairs[key])
            extra=[k+'：'+v for k,v in pairs.items() if k not in ['题号','序号','题型','题干','知识点','答案','解析',*'ABCDEFGH']]
            if extra:out.append('表格附注：'+'　'.join(extra))
        return '\n'.join(out)
    labels=list(map(label,rows[0]))
    if '答案' in labels and ('题号' in labels or '序号' in labels):
        out=['参考答案']
        for row in rows[1:]:
            pairs=dict(zip(labels,row))
            num=pairs.get('题号') or pairs.get('序号')
            if num and pairs.get('答案'):out.append(re.sub(r'\.0$','',num)+'. '+pairs['答案'])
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
        for part in content.replace('\r\n','\n').split('\f'):
            lines=part.splitlines()
            if lines and '\t' in lines[0] and re.search('题目|题干|问题',lines[0]):
                yield sheet(line.split('\t') for line in lines),'工作表 文本'
            else:yield part,'文本'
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
                        yield '\n'.join(sheet([[c.text for c in r.cells] for r in s.table.rows]) if s.has_table else getattr(s,'text','') for s in sorted(slide.shapes,key=lambda x:(x.top or 0,x.left or 0)) if not s.is_placeholder or s.placeholder_format.type not in (13,15,16)),'幻灯片文本回退'
                    return
                raise
        slides={}
        if ext=='pptx':
            try:
                from pptx import Presentation
                for n,slide in enumerate(Presentation(path).slides):
                    shapes=sorted(slide.shapes,key=lambda s:(s.top or 0,s.left or 0))
                    if any(s.has_table and any(c.text.strip() in ('题目','题干','问题') for c in s.table.rows[0].cells) for s in shapes):
                        slides[n]='\n'.join(sheet([[c.text for c in r.cells] for r in s.table.rows]) if s.has_table else getattr(s,'text','') for s in shapes)
            except Exception:slides={}
        # Serialize native PDF calls with previews, never network OCR or DB writes.
        with pdf_lock:
            doc=fitz.open(path.with_suffix('.pdf'))
            count=len(doc)
        try:
            for index in range(count):
                txt=''
                try:
                    with pdf_lock:txt,mode=pdf_page(doc,index)
                    if index in slides:txt,mode=slides[index],'幻灯片表格'
                    elif mode=='OCR':txt=ocr(preview(path,index+1)) or txt
                    yield txt,mode
                except CloudError as e:yield txt or '',"识别失败 · "+str(e)
                except Exception as e:yield '',"读取失败 "+type(e).__name__
        finally:
            with pdf_lock:doc.close()

