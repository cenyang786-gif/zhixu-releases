"""Keep logical Word paragraphs and map them to the original print layout."""
import re,unicodedata,bisect
from collections import Counter
import docx
from docx.oxml.ns import qn
from extract import NUM,ANS,OPT,CHAP,INLINE,detect,kind,options
from engine import TYPES

PAREN=re.compile(r'^[（(]\s*(\d+)\s*[）)]')
SECTION=re.compile(r'^(?:[一二三四五六七八九十]+[、.．]\s*)?(选择题?|单项选择题?|单选题?|多项选择题?|多选题?|判断题?|填空题?|简答题?|名词解释题?|计算题?|分析题?|论述题?|编程题?|画图题?|用例图|应用题)(?:[（(].*)?$')
def norm(s):return re.sub(r'\s','',unicodedata.normalize('NFKC',s))
def pagemap(pages):
    bounds=[]
    doc=''
    for text,mode in pages:
        doc+=norm(text)
        bounds.append(len(doc))
    pos=0
    def find(text):
        nonlocal pos
        key=norm(text)
        if not key:return 1,False,''
        for n in (48,22,12,6):
            at=doc.find(key[:n],pos)
            if at>=0 and at-pos<=1800:
                pos=at+min(n,len(key))
                return bisect.bisect_right(bounds,at)+1,True,doc[max(at-12,0):at]
        return min(len(bounds),bisect.bisect_right(bounds,pos)+1),False,''
    return find

def structured(path,pages,fid):
    if path.suffix!='.docx' or not pages or any(mode=='OCR' for _,mode in pages):return
    d=docx.Document(path)
    ps=[p for p in d.paragraphs if p.text.strip()]
    lists=sum(p._p.find('.//'+qn('w:numId')) is not None for p in ps)
    markers=sum(bool(ANS.match(s.strip())) for p in ps for s in p.text.splitlines())
    numbered=sum(bool(NUM.match(p.text)) for p in ps)
    outline=sum(bool(PAREN.match(p.text)) for p in ps)
    if not ((markers>=2 and markers==numbered+lists) or (outline>=3 and any(SECTION.fullmatch(p.text.strip()) for p in ps))):return
    find=pagemap(pages)
    qs=[]
    issues=[]
    chapter=hint=''
    q=a=None
    heads=0
    def candidate(text,method,uncertain=False):
        nonlocal a
        a=dict(num=q['num'],answer=text,analysis='',file=fid,page=page,chapter=chapter,
               method=method,uncertain=uncertain or not located)
        q['candidates'].append(a)
    for p in ps:
        listed=p._p.find('.//'+qn('w:numId')) is not None
        underline=any(r.underline and r.text.strip() for r in p.runs)
        bold=any(r.bold and r.text.strip() for r in p.runs)
        for j,raw in enumerate(p.text.splitlines()):
            s=raw.strip()
            if not s:continue
            page,located,before=find(s)
            if CHAP.match(s):
                chapter=s
                hint=''
                q=a=None
                continue
            sec=SECTION.fullmatch(s)
            if sec:
                name=sec[1]
                hint=kind(name) or (TYPES[0] if name=='选择' else TYPES[9] if name in ('用例图','应用题') else '')
                q=a=None
                continue
            if s.startswith(('（注：','(注：')):
                issues.append([page,s])
                continue
            if ANS.match(s):
                if not q:return
                candidate(ANS.sub('',s,count=1),'同题标注')
                continue
            m=NUM.match(s)
            paren=PAREN.match(s) if outline>=3 else None
            if j==0 and (listed or m or paren or (bold and hint==TYPES[5])):
                heads+=1
                auto=re.search(r'(\d+)[.、)]$',before) if listed else None
                match=m or paren or auto
                number=match[1] if match else ''
                a=None
                q=dict(num=number,body=raw,file=fid,page=page,chapter=chapter,topic='',hint=hint,
                  candidates=[],review=not located or (listed and not number) or not match)
                if not located:issues.append([page,'页码需核对 · '+s[:45]])
                qs.append(q)
                if paren and hint==TYPES[2] and re.search(r'[√×✓✗]$',s):
                    candidate(s[-1],'原题末尾的判断标记',True)
                    q['body']=s[:-1]
                elif paren and INLINE.search(s):
                    q['body']=INLINE.sub('　',s)
                    for hit in INLINE.finditer(s):candidate(hit[1],'题干括号内标记',True)
                elif paren and underline and hint in (TYPES[0],TYPES[3]):
                    pieces=[]
                    for run in p.runs:
                        if not run.text:continue
                        marked=bool(run.underline)
                        if pieces and pieces[-1][0]==marked:pieces[-1][1]+=run.text
                        else:pieces.append([marked,run.text])
                    if ''.join(x for _,x in pieces)==raw:
                        q['body']=''.join('____' if marked else x for marked,x in pieces)
                        for marked,x in pieces:
                            if marked and x.strip():candidate(x,'Word 下划线选区',True)
                        q['hint']=TYPES[3]
                elif paren and hint in (TYPES[0],TYPES[3],TYPES[2]):
                    q['review']=True
                continue
            if q is None:
                issues.append([page,s])
            elif (OPT.match(s) or (hint==TYPES[0] and re.match(r'^[A-H][\u4e00-\u9fff]',s))) and hint in ('',TYPES[0],TYPES[1]):
                q['body']+='\n'+raw
            elif a and a['method'] in ('同题标注','加粗题目后的原文'):
                a['answer']+=('\n' if a['answer'] else '')+raw
            elif hint==TYPES[5] and not q['num']:
                candidate(raw,'加粗题目后的原文',True)
            else:q['body']+='\n'+raw
    if not qs or heads<max(numbered+lists,outline) or (markers and markers!=sum(1 for q in qs for a in q['candidates'] if a['method']=='同题标注')):return
    for q in qs:
        ans=next((a['answer'] for a in q['candidates']),'')
        ty=detect(q['body'],q.pop('hint'),ans,'')
        if ty==TYPES[-1] and ans and len(ans)>45:ty=TYPES[8] if re.search('分析|对比|设计|排查',q['body']) else TYPES[5]
        if ty==TYPES[-1] or (ty in TYPES[:2] and not options(q['body'])):q['review']=True
        q['type']=ty
    for i,(text,mode) in enumerate(pages,1):
        if not text.strip() or mode=='图文' or '回退' in mode:issues.append([i,mode+' · 请核对原文布局和图表'])
    if d.tables:issues.append([1,'文档含表格，请对照原件框选相关内容'])
    return dict(questions=qs,keys=[],issues=issues,detected=heads,ai=0,failed=0,numbered=numbered+lists+outline,method='Word 结构识别')

