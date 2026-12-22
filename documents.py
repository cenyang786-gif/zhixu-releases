import sys,subprocess,re,io,threading
from pathlib import Path
from engine import ocr,CloudError
import pymupdf as fitz
from PIL import Image,ImageOps

FORMATS='pdf doc docx txt jpg jpeg png ppt pptx xls xlsx'.split()
pdf_lock=threading.Lock()

# Shared import/export schema. These assets also ship in signed online patches.
TEMPLATE_TITLE='知序题目模板'
OPTION_FIELDS=['选项'+k for k in 'ABCDEFGH']
TEMPLATE_FIELDS=['题型','学科','章节','知识点','题干','标准答案','解析',*OPTION_FIELDS]

def template_examples():
    import json
    raw=(Path(__file__).parent/'static/template_examples.txt').read_text('utf8')
    return [dict(zip(TEMPLATE_FIELDS,[ty,'计算机基础',chapter,topic,stem,answer,note,*options]))
            for ty,chapter,topic,stem,options,answer,note in json.loads(raw)]

def template_text(row):
    fields=['题型','学科','章节','知识点','题干',*OPTION_FIELDS,'标准答案','解析']
    return '\n'.join('【'+key+'】'+row[key] for key in fields if key in row and (row[key] or key not in OPTION_FIELDS))+'\n【结束】'

def template_file(fmt,rows=None):
    if fmt=='docx':
        import base64
        return base64.b64decode((Path(__file__).parent/'static/template_word.txt').read_bytes())
    if fmt=='txt':
        intro=('# '+TEMPLATE_TITLE+'\n复制从题型到结束的整段，保留字段名和结束标记。未改动的示例自动跳过。\n'
               '每题填写学科、题型、题干、标准答案。章节、知识点和解析可留空。选择题可填写选项 A 至 H。\n'
               '多行内容直接换行，行首的【】仅用于字段标签。请保存为 UTF-8。')
        return ('\n\n'.join([intro,*map(template_text,template_examples())])+'\n').encode('utf-8-sig')
    if fmt!='xlsx':raise ValueError('请选择 Word、Excel 或 TXT 模板')
    from openpyxl import Workbook
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.utils import get_column_letter
    from engine import TYPES
    book=Workbook()
    book.properties.creator='知序刷题'
    ws=book.active
    ws.title='题目录入'
    ws.freeze_panes='C4'
    ws.sheet_view.showGridLines=False
    for i,width in enumerate([19,18,24,20,50,42,46]+[22]*8,1):
        ws.column_dimensions[get_column_letter(i)].width=width
    ws.append([TEMPLATE_TITLE])
    ws.append(['一行一题，保留前 3 行。可改写示例或在下方新增，未改动的示例会跳过。单选填 B，多选填 AC，多空用中文分号分隔。'])
    ws.append(TEMPLATE_FIELDS)
    if rows is not None:ws['A2']='已核对的题目。请保留前 3 行。选择题填写选项字母，多空答案用中文分号分隔。'
    for i,row in enumerate(template_examples() if rows is None else rows,4):
        for j,key in enumerate(TEMPLATE_FIELDS,1):
            # A pasted formula or a code answer beginning with "=" is literal text.
            cell=ws.cell(i,j,row.get(key,''))
            cell.data_type='s'
    for i in range(1,max(30,ws.max_row)+1):
        ws.row_dimensions[i].height=({1:38,2:34,3:28,10:108,14:106}.get(i,78 if rows is not None or i<=15 else 46))
        for j in range(1,len(TEMPLATE_FIELDS)+1):
            cell=ws.cell(i,j)
            heading=i<=3 and i!=2
            bg=('183567' if i==1 else 'E8EFFC' if i==2 else ('086252' if j==6 else '2955A2') if heading
                else ('DEF4EB' if i%2 else 'EAF9F3') if j==6 else 'EFF4FD' if i%2 else 'F9FBFF')
            cell.fill=PatternFill('solid',fgColor=bg)
            cell.font=Font(name='微软雅黑',size=15 if i==1 else 10,bold=heading,color='FFFFFF' if heading else '075448' if j==6 else '1B3556')
            cell.alignment=Alignment(wrap_text=True,vertical='center',horizontal='left',indent=1)
            if i>3:cell.number_format='@'
    ws.merge_cells('A1:G1')
    ws.merge_cells('A2:G2')
    menu=DataValidation(type='list',formula1='"'+','.join(TYPES)+'"',allow_blank=True,showErrorMessage=True)
    menu.error='请在下拉列表中选择题型'
    ws.add_data_validation(menu)
    menu.add('A4:A1048576')
    out=io.BytesIO()
    book.save(out)
    return out.getvalue()

class TemplateError(ValueError):pass

def template_rows(path):
    """Return (location, fields) records or None for ordinary study material."""
    suffix=path.suffix.lower()
    if suffix=='.txt':
        with path.open('rb') as f:
            if TEMPLATE_TITLE.encode() not in f.read(160):return None
        try:text=path.read_text('utf-8-sig')
        except UnicodeError:raise TemplateError('请将 TXT 模板保存为 UTF-8')
        rows=[]
        row={}
        for i,line in enumerate(text.splitlines(),1):
            m=re.match(r'^\s*【([^】]+)】(.*)$',line)
            if not m:
                if row:row[key]+='\n'+line
                elif rows and line.strip():raise TemplateError(f'第 {i} 行内容不在题型与结束标记之间')
                continue
            key,value=m.groups()
            if key=='结束':
                if value.strip() or not row:raise TemplateError(f'第 {i} 行结束标记位置有误')
                rows.append((f'第 {first} 行',row))
                row={}
                continue
            if not row:
                if key!='题型':raise TemplateError(f'第 {i} 行需要先填写【题型】')
                first=i
            if key not in TEMPLATE_FIELDS or key in row:raise TemplateError(f'第 {i} 行字段未知或重复，请检查字段名和结束标记')
            row[key]=value
        if row:raise TemplateError(f'第 {first} 行开始的题目缺少【结束】')
        return rows
    if suffix not in ('.docx','.xlsx'):return None
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            part='word/document.xml' if suffix=='.docx' else 'xl/worksheets/sheet1.xml'
            if part not in z.namelist():return None
            if suffix=='.xlsx' and 'xl/sharedStrings.xml' in z.namelist():
                with z.open('xl/sharedStrings.xml') as f:shared=f.read(16384)
            else:shared=b''
            with z.open(part) as f:head=f.read(65536)
            import html
            signature=html.unescape((head+shared).decode('utf8','ignore'))
            if TEMPLATE_TITLE not in signature and not all(k in signature for k in ['题型','标准答案','题干','知识点','学科']):return None
            images=any(n.startswith('xl/media/') for n in z.namelist())
    except zipfile.BadZipFile:return None
    rows=[]
    if suffix=='.docx':
        import docx
        doc=docx.Document(path)
        if not any(TEMPLATE_TITLE in p.text for p in doc.paragraphs) and doc.core_properties.title!=TEMPLATE_TITLE:return None
        for i,table in enumerate(doc.tables,1):
            label=f'第 {i} 张表'
            row={}
            for r in table.rows:
                cells=r.cells
                if len(cells)!=2:raise TemplateError(label+'应保留字段名和内容两列')
                key=cells[0].text.strip().replace(' ','')
                if not key and not cells[1].text.strip():continue
                if key not in TEMPLATE_FIELDS or key in row:raise TemplateError(label+'字段未知或重复，请复制整张表来新增题目')
                if cells[1]._tc.xpath('.//w:drawing|.//w:pict|.//w:tbl|.//m:oMath'):
                    raise TemplateError(label+'含图片、嵌套表格或公式对象，请转成文字。参考图可在导入后添加')
                row[key]=cells[1].text
            rows.append((label,row))
    else:
        import openpyxl
        book=openpyxl.load_workbook(path,read_only=True,data_only=False,keep_links=False)
        try:
            if not any(s['A1'].value==TEMPLATE_TITLE for s in book):return None
            if images:raise TemplateError('Excel 模板含图片，请先填文字，导入后可添加答案图片')
            for ws in book:
                if ws['A1'].value!=TEMPLATE_TITLE:raise TemplateError('请把所有题目填在模板工作表中，删除无关工作表')
                cells=ws.iter_rows(min_row=3)
                header=[str(c.value or '').strip() for c in next(cells,())]
                if sorted(filter(bool,header))!=sorted(TEMPLATE_FIELDS):raise TemplateError('请保留第 3 行的全部模板列名')
                for i,values in enumerate(cells,4):
                    row={}
                    for key,cell in zip(header,values):
                        if cell.value is None:continue
                        if not key or cell.data_type in ('f','e'):
                            raise TemplateError(f'{ws.title} 第 {i} 行有未命名列、公式或错误值，请使用纯文本')
                        row[key]=str(cell.value)
                    if row:rows.append((f'{ws.title} 第 {i} 行',row))
        finally:book.close()
    return rows

def region_text(path,num,rect):
    """Select glyph centres in the same rotated viewport as the preview."""
    if path.suffix in ('.jpg','.jpeg','.png','.zhixu'):return ''
    pdf=path.with_suffix('.pdf')
    if not pdf.is_file():raise ValueError('此页没有原图，请从文字区选择答案')
    with pdf_lock,fitz.open(pdf) as doc:
        page=doc[num-1]
        bounds=page.rect
        clip=fitz.Rect(*(v*(bounds.width if i%2==0 else bounds.height) for i,v in enumerate(rect)))*page.derotation_matrix
        blocks=page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES,sort=True)['blocks']
        lines=[]
        for block in blocks:
            for line in block.get('lines',[]):
                text=[]
                for span in line['spans']:
                    for char in span['chars']:
                        x,y,r,b=char['bbox']
                        if fitz.Point((x+r)/2,(y+b)/2) in clip:text.append(char['c'])
                if value:=''.join(text).strip():lines.append(value)
        return '\n'.join(lines)

def preview(path,num):
    if path.suffix=='.zhixu':
        import zipfile
        with zipfile.ZipFile(path) as archive:
            try:raw=archive.read(f'images/{int(num)}.png')
            except KeyError:raise ValueError('题库包此页没有图片') from None
        return Image.open(io.BytesIO(raw)).convert('RGBA')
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

