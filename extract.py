"""Candidate detection, independent count audit and verbatim source matching."""
import re,unicodedata
from collections import defaultdict
import engine
from engine import TYPES

NUM=re.compile(r'^\s*(?:[【\[]\s*第\s*|第\s*)?(\d{1,6})\s*(?:题\s*[】\]]?[：:.、]?|[、)）:：．]|[.](?!\d))\s*')
LABEL=r'(?:【|\[)?(?:参考答案|正确答案|标准答案|答案|(?<![简问])答|参考解答|解答|(?<![理了])解)(?:】|\])?\s*[:：]\s*|【(?:参考答案|正确答案|答案|答)】\s*|(?:参考答案|标准答案|答案)\s+(?=\S)'
EXPL=r'(?:【|\[)?(?:答案解析|解析|解题思路|评分标准|分析说明)(?:】|\])?\s*[:：]\s*|【(?:答案解析|解析)】\s*'
ANS=re.compile(LABEL)
EXP=re.compile(EXPL)
OPT=re.compile(r'(?<![a-zA-Z])(?:[（(【\[]\s*)?([A-HＡ-Ｈ])[ \t]*[.．、:：)）】\]][ \t]*')
SHORT=re.compile(r'^(?:[A-HＡ-Ｈ][,，、\s]*){1,8}$|^(?:正确|错误|对|错|是|否|√|×|✓|✗|true|false|[TF])$',re.I)
INLINE=re.compile(r'(?<=[（(])\s*([A-HＡ-Ｈ](?:[,，、 ]?[A-HＡ-Ｈ]){0,7}|正确|错误|对|错|√|×|✓|✗|✔|✘|T|F)\s*(?=[）)])')
CHAP=re.compile(r'^(?:第[一二三四五六七八九十百\d]+[章节单元篇]|章节[:：]|Chapter\s*\d)',re.I)
TYPE_WORDS=['单项选择|单选|选择题','多项选择|多选|不定项','判断|是非','填空','名词解释|术语解释','简答|问答','论述','计算题','分析题|案例分析','画图|绘图|作图','编程|程序设计','其他题型']
def kind(s):
    for i in [1,0,*range(2,12)]:
        if re.search(TYPE_WORDS[i],s):return TYPES[i]
    return ''

# Restrict type labels to headings and explicit annotations, never prose in an option.
TYPE_NAME=r'(?:'+'|'.join(TYPE_WORDS)+r'|选择|应用题|用例图)题?'
TYPE_HEADER=re.compile(r'^(?:(?:[一二三四五六七八九十百]+|\d+)[、.．]\s*)?(?:[【\[(（]?(?:知识点|考点|题型)[】\])）]?\s*[:：·\-]?\s*)?[【\[(（]?('+TYPE_NAME+r')[】\])）]?(?:知识点|考点|复习要点)?(?:[（(].*?[）)])?[:：]?$')
TYPE_TAG=re.compile(r'(?:[【\[(（](?:题型[:：]?)?|题型[:：])('+TYPE_NAME+r')(?:[】\])）]|$|[，,；;])')

def type_name(name):
    return kind(name) or {'选择':TYPES[0],'应用题':TYPES[8],'用例图':TYPES[9]}.get(name,'')

def heading_type(text):
    s=re.sub(r'\s+','',text)
    if NUM.match(s) and (INLINE.search(s) or s.endswith('选择')):return ''
    m=TYPE_HEADER.fullmatch(s)
    if m:
        sub=TYPE_TAG.search(s[m.end(1):])
        return type_name(sub[1] if sub else m[1])
    return ''

def declared_type(text):
    s=re.sub(r'\s+','',text.split('\n',1)[0])
    s=re.sub(r'^(?:【第\d+题】|[（(]\d+[）)]|\d+[、.．:：)）])','',s)
    m=TYPE_TAG.search(s) or re.match(r'^('+TYPE_NAME+r')[:：]',s)
    return type_name(m[1]) if m else ''

PAGE_TOKEN=r'(?:第\s*\d+\s*页(?:\s*[,，/、]?\s*共\s*\d+\s*页)?|[-—–－]{1,3}\s*\d+\s*[-—–－]{1,3}|Page\s*\d+(?:\s*of\s*\d+)?)'
def clean_page(text,page,mode):
    if mode.startswith(('工作表','Word 表格','幻灯片表格')):return text
    rows=text.strip().splitlines()
    for i in sorted({0,len(rows)-1},reverse=True) if rows else []:
        line=rows[i].strip()
        if re.fullmatch(PAGE_TOKEN,line,re.I):
            rows[i]=''
        elif i and re.fullmatch(r'\d{1,5}(?:\s*/\s*\d{1,5})?',line):
            prev=next((r.strip() for r in reversed(rows[:i]) if r.strip()),'')
            # A bare numeral can itself be a correct answer or a numeric option.
            if (int(line.split('/')[0])==page and (selection_letters(ANS.sub('',prev,count=1))
                    or truth_value(prev) is not None or (OPT.match(prev) and prev[OPT.match(prev).end():].strip()))):
                rows[i]=''
    return '\n'.join(rows)

def clean_choice_answer(answer,page):
    text=answer.strip()
    m=re.fullmatch(r'(.+?)\s*('+PAGE_TOKEN+r')',text,re.I|re.S)
    if not m:m=re.fullmatch(r'(.+?)\s*\n\s*(\d{1,5}(?:\s*/\s*\d+)?)',text)
    if not m:m=re.fullmatch(r'(.+?)\s+('+str(page)+r'(?:\s*/\s*\d+)?)',text,re.S)
    if m and selection_letters(m[1]):return m[1].strip()
    return answer

def option_line(text):
    return OPT.match(text) or re.match(r'^([A-H])(?=[\u4e00-\u9fff])',text)

def stem_marks(raw):
    # A run of (A) ... (B) labels is an option group, not an answer key.
    marks=list(INLINE.finditer(raw))
    if not marks:return []
    labels=list(OPT.finditer(raw))
    for a,b in zip(labels,labels[1:]):
        if a[1] in ('A','Ａ') and b[1] in ('B','Ｂ'):
            return [m for m in marks if m.start()<a.start()]
    return marks

def mask_marks(raw,marks):
    for mark in reversed(marks):raw=raw[:mark.start()]+'　'+raw[mark.end():]
    return raw

def option_matches(body):
    matches=[m for m in OPT.finditer(body)
             if not (m.start() and body[m.start()-1].isalnum() and body[m.start()] in 'ABCDEFGHＡＢＣＤＥＦＧＨ'
                     and not re.match(r'[A-HＡ-Ｈ][.．、]',body[m.start():]))]
    # Parenthetic references inside an option are not additional labels.
    if len(matches)>=2 and matches[0][0][0] in 'AＡ':
        matches=[m for m in matches if m[0][0] not in '（(【[' or not body[:m.start()].split('\n')[-1].strip()]
    if len(matches)<3 or matches[0][1] not in ('A','Ａ') or re.search(r'(?<!\S)[A-H][\u4e00-\u9fff]',body):
        loose=list(re.finditer(r'(?<!\S)([A-H])(?:\s*[.．、:：)）]\s*|(?=[\u4e00-\u9fff]))',body))
        if (len(matches)<2 or matches[0][1] not in ('A','Ａ')) and len(loose)>len(matches) and ''.join(m[1] for m in loose)=='ABCDEFGH'[:len(loose)]:matches=loose
    if len(matches)>=2:
        # An A/B group with separate lines can contain inline references
        # such as “与 C. 对比”. Prefer the complete, contiguous line labels.
        starts=[m for m in matches if not body[body.rfind('\n',0,m.start())+1:m.start()].strip()]
        labels=''.join(unicodedata.normalize('NFKC',m[1]) for m in starts)
        if len(starts)>=2 and labels=='ABCDEFGH'[:len(starts)] and matches[-1] is starts[-1] and starts[0] is matches[0]:
            matches=starts
    return matches

def options(body):
    matches=option_matches(body)
    opts=[]
    for i,m in enumerate(matches):
        letter=chr(ord(m[1])-65248) if ord(m[1])>127 else m[1]
        if letter!=chr(65+len(opts)):continue
        opts.append([letter,body[m.start():matches[i+1].start() if i+1<len(matches) else None].strip()])
    return opts if len(opts)>1 else []

def option_fields(q):
    if 'edited_options' in q:return q['edited_stem'],q['edited_options']
    body=q['body']
    marks=option_matches(body)
    if not marks:return body,[]
    return body[:marks[0].start()].strip(),[body[m.end():marks[i+1].start() if i+1<len(marks) else None].strip() for i,m in enumerate(marks)]

def question_options(q):
    if 'edited_options' not in q:return options(q['body'])
    return [[chr(65+i),chr(65+i)+'. '+v] for i,v in enumerate(q['edited_options'])]

def display_body(q):
    if 'edited_options' not in q:return q['body']
    return '\n'.join([q['edited_stem']]+[v for _,v in question_options(q)])

def truth_value(text):
    s=unicodedata.normalize('NFKC',str(text)).strip().lower()
    s=re.sub(r'^(?:正确答案|参考答案|标准答案|答案)\s*:?\s*','',s)
    s=s.strip('()[]【】 .。')
    if s in ('对','正确','是','true','t','√','✓','✔'):return True
    if s in ('错','错误','否','false','f','×','✗','✘','x'):return False

def selection_letters(answer):
    text=unicodedata.normalize('NFKC',answer or '').strip().upper()
    text=re.sub(r'^(?:正确答案|参考答案|标准答案|答案|选择|选项|选)\s*:?\s*','',text)
    if not re.fullmatch(r'[(【\[]?\s*[A-H](?:[\s,、;]*[A-H])*\s*[)】\]]?[。.]?',text):return ''
    return ''.join(sorted(set(re.findall('[A-H]',text))))

def choice_label(body):
    prefix=re.sub(r'^\s*(?:[（(]?\d+[）).．、:：]\s*)?','',body)
    m=re.match(r'[【\[(（]?\s*(单项选择|单选|多项选择|多选|不定项)(?:题)?[】\])）:：\s]',prefix)
    if m:return kind(m[1])
    m=re.search(r'[【\[(（](单项选择|单选|多项选择|多选|不定项)题?[】\])）]',body[:100])
    return kind(m[1]) if m else ''

def detect(body,hint,ans,ai):
    declared=declared_type(body)
    if declared:return declared
    explicit=kind(body[:16]) if re.search(r'【|\[|题[：:）】\]]',body[:18]) else ''
    opts=options(body)
    label=choice_label(body)
    if label:return label
    if explicit and explicit not in TYPES[:2]:return explicit
    if opts:
        if hint in TYPES[:2]:return hint
        letters=selection_letters(ans)
        if letters:return TYPES[int(len(letters)>1)]
        return TYPES[1] if ai==TYPES[1] else TYPES[0]
    if hint:return hint
    if truth_value(ans) is not None:return TYPES[2]
    if re.search(r'_{2,}|＿{2,}|[（(]\s*[)）]',body) and not re.search('判断',body) and not SHORT.fullmatch(ans):return TYPES[3]
    for i,p in [(2,r'判断|是否正确'),(4,'名词解释|解释术语'),(6,'论述|试论'),(9,'画出|画图|绘制|作图'),(10,'编程|编写.*程序|写出.*代码'),(7,'计算|求解'),(8,'分析'),(5,'简述|简答|什么是|请说明')]:
        if re.search(p,body):return TYPES[i]
    if SHORT.fullmatch(ans) and not re.fullmatch('[A-H]+',ans):return TYPES[2]
    return ai or TYPES[-1]

def choice_starts(lines):
    """Recognize an unnumbered stem immediately before a fresh A/B group."""
    starts=set()
    for i,(_,raw) in enumerate(lines):
        s=raw.strip()
        if not s or option_line(s) or ANS.match(s) or EXP.match(s) or CHAP.match(s):continue
        if SHORT.fullmatch(s) or re.fullmatch(r'(?:参考|标准|正确)?答案[：:]?',s):continue
        # Match both options on the stem line or on following lines.
        stem=mask_marks(s,stem_marks(s))
        first=OPT.search(stem)
        a=first or (option_line(lines[i+1][1].strip()) if i+1<len(lines) else None)
        if a and a[1] in ('A','Ａ'):
            group='\n'.join([stem]+[v.strip() for _,v in lines[i+1:i+3]])
            if options(group):starts.add(i)
    return starts

def option_sequence_valid(body):
    marks=option_matches(body)
    labels=''.join(unicodedata.normalize('NFKC',m[1]) for m in marks)
    if len(labels)<2 or labels!='ABCDEFGH'[:len(labels)]:return False
    return all(body[m.end():marks[i+1].start() if i+1<len(marks) else None].strip()
               for i,m in enumerate(marks))

def parse(pages,fid,progress=lambda *_:None,use_ai=True):
    lines=[]
    issues=[]
    for p,(text,mode) in enumerate(pages,1):
        if not text.strip():issues.append([p,'空页或无法读取，请对照原件'])
        if mode in ('OCR','图文') or '回退' in mode:issues.append([p,mode+' · 请核对文字、表格和图形'])
        for raw in clean_page(text,p,mode).splitlines():
            raw=re.sub(r'(?<!\S)([a-hａ-ｈ])(?=[.．、:：)）](?![a-z]))',lambda m:m[1].upper(),raw)
            raw=re.sub(r'^((?:参考|正确|标准)?答案\s*[:：]\s*[A-HＡ-Ｈa-h](?:[,，、 ]?[A-HＡ-Ｈa-h])*)\s*(?:'+PAGE_TOKEN+r')$',r'\1',raw.strip(),flags=re.I)
            # A compact answer key can contain several numbered answers in one row.
            raw=re.sub(r'^(?:参考|标准|正确)?答案\s*[:：]\s*(?=\d+[.、．:：]\s*[A-H√×对错])','参考答案\n',raw.strip())
            raw=re.sub(r'(?<=\s)(?=\d+[.、．:：]\s*(?:正确|错误|[A-H√×对错、，,]+)(?:\s|$))','\n',raw)
            # Keep inline answer labels separate from the student-facing stem.
            raw=re.sub(r'(?<=\s)(?=\d+[.、．]\s*[A-H对错√×]+(?:\s|$))','\n',raw)
            for part in raw.splitlines():
                cuts=sorted(set([0,len(part)]+[m.start() for m in re.finditer(LABEL+'|'+EXPL,part)
                    if not re.fullmatch(r'\s*(?:第\s*)?\d+[题.．、:：)）]\s*',part[:m.start()])]))
                for a,b in zip(cuts,cuts[1:]):
                    if part[a:b].strip():lines.append((p,part[a:b].rstrip()))
    hints={}
    failed=0
    start=0
    # The entire document is scanned below. For fully structured true/false
    # sheets use one model pass to inspect the layout instead of repeatedly
    # generating the same labels for hundreds of identical pairs.
    uniform=len(lines)>20 and kind(lines[0][1])==TYPES[2] and all(
        NUM.match(row) if i%2 else ANS.match(row) and SHORT.fullmatch(ANS.sub('',row,count=1))
        for i,(_,row) in enumerate(lines[1:],1))
    while use_ai and engine.current and start<len(lines):
        stop=start
        size=0
        while stop<len(lines) and stop-start<(9 if uniform else 80) and size<6500:
            size+=len(lines[stop][1])
            stop+=1
        progress(start,len(lines))
        try:
            rows=engine.locate([s for _,s in lines[start:stop]])
            for k,(ty,topic,a) in rows.items():
                old=hints.get(start+k)
                if old is None or (a is not None and old[2] is None):
                    hints[start+k]=(ty,topic,start+a if a is not None else None)
        except Exception as e:
            failed+=1
            error=str(e) if isinstance(e,(engine.CloudError,engine.PromptError)) else type(e).__name__
            issues.append([lines[start][0],'AI 分段未完成 · '+error+'，请核对规则提取结果'])
            if isinstance(e,engine.PromptError) or '401' in error or '402' in error or '403' in error:break
        if uniform or stop==len(lines):break
        # Retain context at chunk edges, but always advance on oversized lines.
        start=stop-min(8,(stop-start)//2)
    choice_heads=choice_starts(lines)
    current_head=None
    qs=[]
    keys=[]
    heads=set()
    suspect=set()
    chapter=hint=''
    variable=False
    section=False
    q=key=None
    field='body'
    def newkey(num,txt,owner=None):
        row=dict(num=num,answer=txt,analysis='',file=fid,page=p,chapter=chapter,method='同题标注' if owner else '题号匹配',uncertain=pages[p-1][1]=='OCR')
        if hint:row['declared']=hint
        keys.append(row)
        if owner:owner['candidates'].append(row)
        return row
    for i,(p,raw) in enumerate(lines):
        s=raw.strip()
        m=NUM.match(s) or re.match(r'^[（(]\s*(\d+)\s*[）)]\s*',s)
        num=m[1] if m else ''
        rest=s[m.end():] if m else s
        if (not i or lines[i-1][0]!=p) and pages[p-1][1].startswith('工作表 '):
            q=key=None
            section=False
            chapter=''
            hint=heading_type(pages[p-1][1][4:])
        ty=kind(s)
        if s.startswith('表格附注：') and pages[p-1][1].startswith(('工作表','幻灯片表格','Word 表格')):continue
        if pages[p-1][1]=='OCR' and re.fullmatch(r'[一二三四五六七八九十]+[、.．].{0,2}',s) and not ty:
            issues.append([p,raw])
            continue
        if CHAP.match(s) and not m:
            if chapter==s and q and p!=q['page']:continue
            chapter=s
            section=bool(section and not q)
            variable=False
            hint=''
            q=key=None
            continue
        if re.fullmatch(r'(?:[一二三四五六七八九十]+、)?(?:参考|标准|正确|试题)?答案(?:及解析|汇总|区)?[：:]?',s) and not (
                q and ANS.match(s) and i+1<len(lines) and not NUM.match(lines[i+1][1])):
            section=True
            hint=''
            if any(CHAP.match(v.strip()) for _,v in lines[i+1:i+3]):chapter=''
            q=key=None
            continue
        header=heading_type(s)
        if header:
            if q and p!=q['page'] and header==q.get('declared') and i+1<len(lines) and option_line(lines[i+1][1].strip()):continue
            variable='不定项' in s
            hint='' if header==TYPES[0] and '单' not in s else header
            if not hint and ('知识点' in s or '考点' in s):hint=header
            q=key=None
            continue
        if section and m and (rest.endswith(('？','?')) or (i+1<len(lines) and OPT.match(lines[i+1][1].strip()))):
            section=False
            issues.append([p,'答案区疑似出现新题 · '+s])
        if section and not m and re.fullmatch(r'(?:\d+\s*[:.、．]?\s*[A-H√×对错]+[\s,，;；]*){2,}',s):
            for number,answer in re.findall(r'(\d+)\s*[:.、．]?\s*([A-H√×对错]+)',s):key=newkey(number,answer)
            continue
        if ANS.match(rest) or (m and (section or SHORT.fullmatch(rest))):
            txt=ANS.sub('',rest,count=1)
            k=NUM.match(txt)
            if k and not m and (section or not q):
                num,txt=k[1],txt[k.end():]
            key=newkey(num or (q['num'] if q else ''),txt,None if num else q)
            field='answer'
            continue
        if section and re.match(r'^\d+\s*[A-H对错√×]',s):
            for number,answer in re.findall(r'(\d+)\s*([A-H对错√×]+)',s):
                key=newkey(number,answer)
            continue
        if EXP.match(s):
            if not key and q:key=newkey(q['num'],'',q)
            if key:
                key['analysis']=raw
                field='analysis'
            else:issues.append([p,s])
            continue
        declared=declared_type(s) if not option_line(s) else ''
        if re.match(r'^(?:知识点|考点)[:：]',s) and q and not declared and not key:
            q['topic']=re.split('[:：]',s,1)[1]
            continue
        likely=bool(re.search(r'[？?]$|^(?:请|简述|试述|解释|计算|画出|论述|分析|什么是)|_{2,}|＿{2,}',s))
        bullet=bool(re.match(r'^[·•●▪]\s*\S',s) and (hint in TYPES[:4] or (i+1<len(lines) and (ANS.match(lines[i+1][1].strip()) or OPT.match(lines[i+1][1].strip())))))
        fresh_group=i in choice_heads and (not q or key or options(q['body']))
        ai_head=i in hints and not SHORT.fullmatch(s) and (not q or key or (hints[i][0] in TYPES[:2] and options(q['body'])))
        # A wrapped final line ending in '?' still belongs to the numbered stem.
        continuation=(q and not key and not m and i in choice_heads and not options(q['body'])
                      and q['hint'] in ('',*TYPES[:2]) and not (q['candidates'] or ai_head))
        if m or (not section and not option_line(s) and not continuation and (likely or bullet or fresh_group or ai_head or declared)):
            heads.add(i)
            current_head=i
            key=None
            field='body'
            ai,topic,_=hints.get(i,('','',None))
            q=dict(num=num,body=raw,file=fid,page=p,chapter=chapter,topic=topic,hint=hint,ai=ai,
                   candidates=[],review=not m or pages[p-1][1]=='OCR' or not rest)
            if declared or hint:q['declared']=declared or hint
            if re.search(r'知识点|考点',s[:16]) and (declared or hint):q['knowledge_point']=True
            if variable or '不定项' in s:q['variable_choice']=True
            if pages[p-1][1]=='OCR':q['ocr']=True
            if (declared or hint) in TYPES[:2]:q['choice_hint']=declared or hint
            inline=stem_marks(raw)
            if inline:
                # Display only a masked copy and retain the full original on disk.
                q['original']=raw
                q['body']=mask_marks(raw,inline)
                for found in inline:
                    a=newkey(num,found[1],q)
                    a.update(method='题干括号内标记',uncertain=a['uncertain'] or len(inline)!=1)
            elif re.search(r'[√×✓✗✔✘]\s*$',s) and hint in ('',TYPES[2]):
                q['body']=s[:-1].rstrip()
                q['hint']=TYPES[2]
                newkey(num,s[-1],q).update(method='原题末尾的判断标记')
            qs.append(q)
        elif (q and key and not section and field=='answer' and key in q['candidates']
              and selection_letters(key['answer']) and option_line(s) and option_line(s)[1] in ('A','Ａ')
              and not options(q['body'])):
            # Some exports put the labelled answer between the stem and the options.
            q['body']+='\n'+raw
            key=None
            field='body'
        elif q and not key and not section and ((selection_letters(s) and options(q['body'])) or (truth_value(s) is not None and q['hint']==TYPES[2])):
            key=newkey(q['num'],s,q)
            field='answer'
        elif continuation and stem_marks(s):
            marks=stem_marks(s)
            q['original']=q['body']+'\n'+raw
            q['body']+='\n'+mask_marks(s,marks)
            for found in marks:
                a=newkey(q['num'],found[1],q)
                a.update(method='题干括号内标记',uncertain=a['uncertain'] or len(marks)!=1)
        elif (q and not key and not section and not continuation and current_head in hints and hints[current_head][2]==i
              and i not in hints and not option_line(s) and not SHORT.fullmatch(s) and truth_value(s) is None
              and not options(q['body']) and hints[current_head][0] not in TYPES[:2]):
            key=newkey(q['num'],raw,q)
            key.update(uncertain=True,method='AI 建议位置')
            field='answer'
        elif key:
            if i in hints and not OPT.match(s):
                suspect.add(i)
                issues.append([p,'AI 疑似题目，已归入答案片段 · '+raw])
            key[field]=(key[field]+'\n'+raw).strip('\n')
        elif q:
            if i in hints and not OPT.match(s):
                suspect.add(i)
                issues.append([p,'AI 疑似题目，已归入上一题 · '+raw])
            q['body']+='\n'+raw
        else:issues.append([p,raw])
    for row in qs:
        row['type']=detect(row['body'],row.pop('hint'),next((c['answer'] for c in row['candidates']),''),row.pop('ai'))
        if row['type']==TYPES[-1] and not kind(row['body']) and not re.search('其他题型',pages[row['page']-1][0]):row['review']=True
    owned={id(c) for row in qs for c in row['candidates']}
    return dict(questions=qs,keys=[c for c in keys if id(c) not in owned],issues=issues,
        detected=len(heads|suspect),ai=len(hints),failed=failed,numbered=sum(bool(NUM.match(s)) for _,s in lines))

def template_parts(pages):
    """Number the transcript once. Adjacent context may finish a stem but cannot start a new one."""
    lines=[]
    for page,(text,mode) in enumerate(pages,1):
        if '失败' in mode:raise ValueError(f'第 {page} 页{mode}，请检查图片识别设置后重试')
        for line in text.splitlines():
            if line.strip():
                for k in range(0,len(line),2400):
                    lines.append([len(lines)+1,page,line[k:k+2400]])
    if not lines:raise ValueError('没有读到文字，请检查原件或图片识别设置')
    keys=[]
    size=0
    for line in reversed(lines):
        if re.match(r'^\s*(?:[一二三四五六七八九十]+[、.])?【?(?:参考|标准|正确)?答案(?:汇总|与解析)?】?\s*[:：]?\s*(?:$|(?=\d+[.、:：]))',line[2]):
            keys=lines[line[0]-1:]
            break
        size+=len(line[2])
        if size>2600:break
    parts=[]
    start=0
    heading=''
    while start<len(lines):
        stop=start
        size=count=0
        hint=heading
        while stop<len(lines):
            text=lines[stop][2]
            if stop>start and (size+len(text)>3000 or stop-start>=70 or (count>=10 and NUM.match(text))):break
            if NUM.match(text):count+=1
            heading=heading_type(text) or heading
            size+=len(text)
            stop+=1
        end=stop
        while end<min(len(lines),stop+14) and size+len(lines[end][2])<=4800:
            size+=len(lines[end][2])
            end+=1
        context=lines[start:end]+[line for line in keys if line[0]>end]
        parts.append(dict(lines=context,first=start+1,last=stop,hint=hint))
        start=stop
    return parts

def template_answer(lines,start,key,ty,value):
    """Keep a candidate only when its cited source supports it."""
    if not value or not key:return ''
    quote=lines[key][1]
    ref=EXP.split(ANS.split(quote)[-1])[0].strip()
    if ty in TYPES[:3]:
        # Bind a numbered answer to this question, not to a neighbour on the same line.
        number=NUM.match(lines[start][1])
        keys=re.findall(r'(?:^|\s)(\d+)[.、:：)）]\s*([A-Ha-hＡ-Ｈ]+|正确|错误|对|错|√|×|✓|✗)(?=\s|$|[,，;；。])',ref)
        if keys:
            matches=[v for n,v in keys if number and n==number[1]]
            if len(matches)!=1:return ''
            ref=matches[0]
        elif ANS.search(quote) is None:
            inline=[m.group() for m in INLINE.finditer(quote)]
            if len(inline)==1:ref=inline[0]
        if ty==TYPES[2]:
            truth=truth_value(value)
            if truth is None or truth_value(ref)!=truth:return ''
            return '正确' if truth else '错误'
        letters=selection_letters(value)
        return letters if letters and selection_letters(ref)==letters else ''
    def compact(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s))
    evidence=compact(ref)
    parts=[compact(s) for s in re.split('[;；]',value)] if ty==TYPES[3] else [compact(value)]
    if not all(parts):return ''
    for n in range(key+1,key+30):
        if n not in lines or len(evidence)>=sum(map(len,parts))+12:break
        line=lines[n][1]
        if NUM.match(line) or EXP.match(line) or ANS.match(line):break
        evidence+=compact(line)
    pos=0
    for part in parts:
        found=evidence.find(part,pos)
        if found<0:return ''
        pos=found+len(part)
    return value

def organize_part(part,subject):
    """Build untrusted drafts only. Display source lines from the transcript, never generated quotes."""
    first,last=part['first'],part['last']
    lines={n:(p,text) for n,p,text in part['lines']}
    prompt=engine.load_prompt('extraction/template',types='、'.join(TYPES))
    text=f'题干起始行范围 {first} 至 {last}，上文题型 {part.get("hint","")}，指定学科 {subject}\n'
    text+='\n'.join(f'{n}|{value}' for n,(_,value) in lines.items())
    records=engine.ask(prompt,text,budget=8192).get('questions')
    if not isinstance(records,list):raise engine.CloudError('未收到题目列表，请重试本段')
    drafts=[]
    for r in records:
        if not isinstance(r,dict):raise engine.CloudError('题目格式不完整，请重试本段')
        def field(key):
            s=r.get(key)
            return s.strip() if isinstance(s,str) else ''
        start,end,key=r.get('start'),r.get('end'),r.get('key')
        if type(start)!=int or start not in lines or not field('stem'):
            raise engine.CloudError('题干或原文定位缺失，请重试本段')
        if not first<=start<=last:continue
        if type(end)!=int or end not in lines or end<start:end=start
        opts=r.get('options') or []
        if not isinstance(opts,list) or len(opts)>8 or not all(isinstance(s,str) for s in opts):
            raise engine.CloudError('选项格式异常或超过 A 至 H，请核对原件')
        ty=field('type')
        ty=ty if ty in TYPES else type_name(ty) or TYPES[-1]
        warning=field('warning')
        if type(key)!=int or key not in lines:key=0
        value=template_answer(lines,start,key,ty,field('answer'))
        if not value:warning='未找到能对应的答案，请对照原文补填或跳过。'+warning
        row=dict(学科=subject or field('subject'),题型=ty,题干=field('stem'),标准答案=value,
                 解析=field('analysis'),章节=field('chapter'),知识点=field('topic'))
        row.update({'选项'+k:v.strip() for k,v in zip('ABCDEFGH',opts)})
        drafts.append(dict(row=row,start=start,end=end,key=key,warning=warning))
    return sorted(drafts,key=lambda q:q['start'])

def direct_answer(q):
    if q.get('num') or len(q['candidates'])!=1 or q.get('generated'):return False
    a=q['candidates'][0]
    if a.get('method')!='同题标注' or a.get('uncertain') or a['file']!=q['file'] or a['page']!=q['page']:return False
    body=q['body']
    text=a['answer'].strip()
    if not text or '\n' in text or not body.strip():return False
    if q['type']==TYPES[3]:
        return bool(re.search(r'_{2,}|＿{2,}|[（(]\s*[)）]',body))
    if q['type']==TYPES[2]:return truth_value(text) is not None
    if q['type'] in TYPES[:2]:
        letters=selection_letters(text)
        return bool(letters and set(letters)<={k for k,_ in options(body)})
    return False

def resolve(q):
    candidates=[c for c in q['candidates'] if c['answer'] or c.get('crop')]
    q.update(answer='',analysis='',source=None,status='暂无标准答案')
    if not candidates:return
    if q['type'] in TYPES[:2]:
        for a in candidates:
            a['answer']=clean_choice_answer(a['answer'],a.get('page',q.get('page',1)))
    if direct_answer(q):q['review']=False
    if q['type'] in TYPES[:3]:
        for a in candidates:
            if a['answer'] and not a.get('analysis'):
                parts=EXP.split(a['answer'],maxsplit=1)
                if len(parts)==2 and (selection_letters(parts[0]) or truth_value(parts[0]) is not None):
                    a['answer'],a['analysis']=[x.strip() for x in parts]
    if q['type'] in TYPES[:2] and not any(a.get('uncertain') for a in candidates):
        if 'edited_options' not in q and not option_sequence_valid(q['body']):
            q['status']='答案待确认'
            return
        letters=selection_letters(candidates[0]['answer'])
        hint=choice_label(q['body']) or q.get('choice_hint')
        if hint in TYPES[:2]:q['type']=hint
        elif letters and not q.get('generated') and len({selection_letters(a['answer']) for a in candidates})==1:q['type']=TYPES[int(len(letters)>1)]
        if not letters and candidates[0]['answer']:
            from grade import choice_key
            if not choice_key(candidates[0]['answer'],question_options(q)):
                q['status']='答案待确认'
                return
        if letters and ((len(letters)>1 and q['type']==TYPES[0]) or (len(letters)==1 and q['type']==TYPES[1] and hint and not q.get('variable_choice') and '不定项' not in q['body']) or not set(letters)<=set(k for k,_ in question_options(q))):
            q['status']='答案待确认'
            return
    for candidate in candidates:
        if candidate.get('method')=='题干括号内标记':
            v=candidate['answer']
            valid=(q['type'] in TYPES[:2] and selection_letters(v)) or (q['type']==TYPES[2] and re.fullmatch('正确|错误|对|错|√|×|✓|✗|✔|✘|T|F',v))
            if not valid:
                q['status']='答案待确认'
                return
    def identity(c):
        v=c['answer']
        if q['type'] in TYPES[:2]:v=selection_letters(v) or v
        elif q['type']==TYPES[2] and truth_value(v) is not None:v=truth_value(v)
        return v,str(c.get('crop'))
    if len({identity(c) for c in candidates})>1 or any(c['uncertain'] for c in candidates) or q['review']:
        q['status']='答案待确认'
        return
    c=candidates[0]
    q.update(answer=c['answer'],analysis=c['analysis'],source=c,status='已确认')

