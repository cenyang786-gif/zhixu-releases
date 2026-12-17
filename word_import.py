"""Keep logical Word paragraphs and map them to the original print layout."""
import re,unicodedata,bisect
from collections import Counter
import docx
from docx.oxml.ns import qn
from extract import NUM,ANS,OPT,CHAP,stem_marks,mask_marks,detect,kind,options,selection_letters,truth_value,EXP
from engine import TYPES

PAREN=re.compile(r'^[（(]\s*(\d+)\s*[）)]')
BRACKET=re.compile(r'^[【\[]\s*第\s*0*(\d+)\s*题\s*[】\]]\s*')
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
    def table_text(tbl):
        rows=[]
        for r in tbl.rows:
            cells=[' '.join(c.text.split()) for c in r.cells]
            if any(cells):rows.append(' | '.join(cells))
        return '\n'.join(rows)
    bracketed=sum(bool(BRACKET.match(p.text.strip())) for p in ps)
    if bracketed>=2:
        if any(OPT.search(p.text) for p in ps):return
        find=pagemap(pages)
        qs,issues,chapter,q,ans_lines,ans_page=[],[],'',None,[],1
        def flush():
            if q is not None and ans_lines:
                q['candidates'].append(dict(num=q['num'],answer='\n'.join(ans_lines),analysis='',file=fid,
                    page=ans_page,chapter=q['chapter'],method='卡片题目后的原文',uncertain=False))
        for block in d.iter_inner_content():
            if hasattr(block,'rows'):
                t=table_text(block)
                if t and q is not None:ans_lines.append(t)
                continue
            text=block.text.strip()
            if not text:continue
            first=text.splitlines()[0].strip()
            page,located,_=find(first)
            if CHAP.match(first) and not BRACKET.match(first):
                chapter=first
                continue
            bm=BRACKET.match(text)
            if bm:
                flush()
                q=dict(num=str(int(bm[1])),body=text,file=fid,page=page,chapter=chapter,topic='',
                       type=TYPES[5],candidates=[],review=not located)
                if not located:issues.append([page,'页码需核对 · '+first[:45]])
                qs.append(q)
                ans_lines=[]
                ans_page=page
            elif q is not None:
                if not ans_lines:ans_page=page
                ans_lines.append(text)
            else:
                issues.append([page,text])
        flush()
        if qs:
            return dict(questions=qs,keys=[],issues=issues,detected=len(qs),ai=0,failed=0,numbered=len(qs),method='Word 卡片结构识别')
    if any(re.fullmatch(r'(?:参考|标准|正确)?答案(?:及解析|汇总|区)?[：:]?',p.text.strip()) for p in ps):
        return  # Use the parser that matches numbered answer sections.
    lists=sum(p._p.find('.//'+qn('w:numId')) is not None for p in ps)
    markers=sum(bool(ANS.match(s.strip())) for p in ps for s in p.text.splitlines())
    numbered=sum(bool(NUM.match(p.text)) for p in ps)
    outline=sum(bool(PAREN.match(p.text)) for p in ps)
    if not ((markers>=2 and markers==numbered+lists) or (outline>=3 and any(SECTION.fullmatch(p.text.strip()) for p in ps))):return
    find=pagemap(pages)
    qs=[]
    issues=[]
    chapter=hint=choice_hint=''
    q=a=None
    heads=0
    def candidate(text,method,uncertain=False):
        nonlocal a
        a=dict(num=q['num'],answer=text,analysis='',file=fid,page=page,chapter=chapter,
               method=method,uncertain=uncertain or not located)
        q['candidates'].append(a)
    page,located=1,True
    for block in d.iter_inner_content():
        if hasattr(block,'rows'):
            t=table_text(block)
            if t and q is not None and (hint==TYPES[5] or not q['candidates']):
                page,located=q['page'],True
                if a and a['method'] in ('同题标注','加粗题目后的原文','表格原文'):
                    a['answer']+=('\n' if a['answer'] else '')+t
                else:
                    candidate(t,'表格原文',False)
            continue
        p=block
        if not p.text.strip():continue
        listed=p._p.find('.//'+qn('w:numId')) is not None
        underline=any(r.underline and r.text.strip() for r in p.runs)
        bold=any(r.bold and r.text.strip() for r in p.runs)
        for j,raw in enumerate(p.text.splitlines()):
            s=raw.strip()
            if not s:continue
            page,located,before=find(s)
            if CHAP.match(s):
                chapter=s
                hint=choice_hint=''
                q=a=None
                continue
            sec=SECTION.fullmatch(s)
            if sec:
                name=sec[1]
                choice_hint=kind(name) if '单' in name or '多' in name else ''
                hint=kind(name) or (TYPES[0] if name=='选择' else TYPES[9] if name in ('用例图','应用题') else '')
                q=a=None
                continue
            if s.startswith(('（注：','(注：')):
                issues.append([page,s])
                continue
            if q and a and EXP.match(s):
                a['analysis']=EXP.sub('',s,count=1)
                continue
            if ANS.match(s):
                if not q:return
                candidate(ANS.sub('',s,count=1),'同题标注')
                continue
            if q and not a and ((hint==TYPES[2] and truth_value(s) is not None) or (options(q['body']) and selection_letters(s))):
                candidate(s,'同题独立答案行')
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
                  candidates=[],review=not located or (listed and not number) or (not match and not (bold and hint==TYPES[5])))
                if not located:issues.append([page,'页码需核对 · '+s[:45]])
                qs.append(q)
                if choice_hint:q['choice_hint']=choice_hint
                if hint==TYPES[2] and re.search(r'[√×✓✗✔✘]$',s):
                    candidate(s[-1],'原题末尾的判断标记',False)
                    q['body']=s[:-1]
                elif hits:=stem_marks(s):
                    q['body']=mask_marks(s,hits)
                    for hit in hits:candidate(hit[1],'题干括号内标记',len(hits)>1)
                elif paren and underline and hint in ('',TYPES[0],TYPES[3]):
                    pieces=[]
                    for run in p.runs:
                        if not run.text:continue
                        marked=bool(run.underline)
                        if pieces and pieces[-1][0]==marked:pieces[-1][1]+=run.text
                        else:pieces.append([marked,run.text])
                    if ''.join(x for _,x in pieces)==raw:
                        q['body']=''.join('____' if marked else x for marked,x in pieces)
                        blanks_ans=[x.strip() for marked,x in pieces if marked and x.strip()]
                        if blanks_ans:candidate('；'.join(blanks_ans),'Word 下划线选区',False)
                        q['hint']=TYPES[3]

                continue
            if q is None:
                issues.append([page,s])
            elif (OPT.match(s) or (hint==TYPES[0] and re.match(r'^[A-H][\u4e00-\u9fff]',s))) and hint in ('',TYPES[0],TYPES[1]):
                q['body']+='\n'+raw
            elif not a and not options(q['body']) and stem_marks(s):
                return  # Resolve continuation-line markers with the following option group.
            elif a and a['method'] in ('同题标注','加粗题目后的原文','表格原文'):
                a['answer']+=('\n' if a['answer'] else '')+raw
            elif hint==TYPES[5] and not q['num']:
                candidate(raw,'加粗题目后的原文',False)
            else:q['body']+='\n'+raw
    if not qs or heads<max(numbered+lists,outline) or (markers and markers!=sum(1 for q in qs for a in q['candidates'] if a['method']=='同题标注')):return
    for q in qs:
        ans=next((a['answer'] for a in q['candidates']),'')
        section=q.pop('hint')
        ty=detect(q['body'],q.get('choice_hint','') if section==TYPES[0] and options(q['body']) else section,ans,'')
        if ty==TYPES[-1] and ans and len(ans)>45:ty=TYPES[8] if re.search('分析|对比|设计|排查',q['body']) else TYPES[5]
        if ty==TYPES[-1] or (ty in TYPES[:2] and not options(q['body'])):q['review']=True
        if not ans and ty in TYPES[:4]:q['review']=True
        q['type']=ty
    for i,(text,mode) in enumerate(pages,1):
        if not text.strip() or mode=='图文' or '回退' in mode:issues.append([i,mode+' · 请核对原文布局和图表'])
    if d.tables:issues.append([1,'文档含表格，请对照原件框选相关内容'])
    return dict(questions=qs,keys=[],issues=issues,detected=heads,ai=0,failed=0,numbered=numbered+lists+outline,method='Word 结构识别')

