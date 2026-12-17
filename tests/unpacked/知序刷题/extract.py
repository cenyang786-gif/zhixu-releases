"""Candidate detection, independent count audit and verbatim source matching."""
import re
from collections import defaultdict
import engine
from engine import TYPES

NUM=re.compile(r'^\s*(?:第\s*)?(\d{1,6})\s*(?:题[：:.、]?|[、)）:：．]|[.](?!\d))\s*')
LABEL=r'(?:【|\[)?(?:参考答案|正确答案|标准答案|答案|(?<![简问])答|参考解答|解答|(?<![理了])解)(?:】|\])?\s*[:：]\s*|【(?:参考答案|正确答案|答案|答)】\s*|(?:参考答案|标准答案|答案)\s+(?=\S)'
EXPL=r'(?:【|\[)?(?:答案解析|解析|解题思路|评分标准|分析说明)(?:】|\])?\s*[:：]\s*|【(?:答案解析|解析)】\s*'
ANS=re.compile(LABEL)
EXP=re.compile(EXPL)
OPT=re.compile(r'(?<![a-zA-Z])([A-HＡ-Ｈ])\s*[.．、:：)）]\s*')
SHORT=re.compile(r'^(?:[A-HＡ-Ｈ][,，、\s]*){1,8}$|^(?:正确|错误|对|错|是|否|√|×|✓|✗|true|false|[TF])$',re.I)
INLINE=re.compile(r'(?<=[（(])\s*([A-HＡ-Ｈ](?:[,，、 ]?[A-HＡ-Ｈ]){0,7}|正确|错误|对|错|√|×|✓|✗)\s*(?=[）)])')
CHAP=re.compile(r'^(?:第[一二三四五六七八九十百\d]+[章节单元篇]|章节[:：]|Chapter\s*\d)',re.I)
TYPE_WORDS=['单项选择|单选|选择题','多项选择|多选|不定项','判断|是非','填空','名词解释|术语解释','简答|问答','论述','计算题','分析题|案例分析','画图|绘图|作图','编程|程序设计','其他题型']
def kind(s):
    for i in [1,0,*range(2,12)]:
        if re.search(TYPE_WORDS[i],s):return TYPES[i]
    return ''

def options(body):
    matches=list(OPT.finditer(body))
    if len(matches)<3:
        loose=list(re.finditer(r'(?<!\S)([A-H])(?:\s*[.．、:：)）]\s*|(?=[\u4e00-\u9fff]))',body))
        if ''.join(m[1] for m in loose).startswith('ABCD'):matches=loose
    opts=[]
    for i,m in enumerate(matches):
        letter=chr(ord(m[1])-65248) if ord(m[1])>127 else m[1]
        if letter!=chr(65+len(opts)):continue
        opts.append([letter,body[m.start():matches[i+1].start() if i+1<len(matches) else None].strip()])
    return opts if len(opts)>1 else []

def detect(body,hint,ans,ai):
    explicit=kind(body[:16]) if re.search(r'【|\[|题[：:）】\]]',body[:18]) else ''
    opts=options(body)
    if explicit:return explicit
    if opts:
        return TYPES[1] if hint==TYPES[1] or len(re.findall('[A-HＡ-Ｈ]',ans))>1 or '多选' in body else TYPES[0]
    if hint:return hint
    if re.search(r'_{2,}|＿{2,}|[（(]\s*[)）]',body) and not re.search('判断',body) and not SHORT.fullmatch(ans):return TYPES[3]
    for i,p in [(2,r'判断|是否正确'),(4,'名词解释|解释术语'),(6,'论述|试论'),(9,'画出|画图|绘制|作图'),(10,'编程|编写.*程序|写出.*代码'),(7,'计算|求解'),(8,'分析'),(5,'简述|简答|什么是|请说明')]:
        if re.search(p,body):return TYPES[i]
    if SHORT.fullmatch(ans) and not re.fullmatch('[A-H]+',ans):return TYPES[2]
    return ai or TYPES[-1]

def parse(pages,fid,progress=lambda *_:None):
    lines=[]
    issues=[]
    for p,(text,mode) in enumerate(pages,1):
        if not text.strip():issues.append([p,'空页或无法读取，请对照原件'])
        if mode in ('OCR','图文') or '回退' in mode:issues.append([p,mode+' · 请核对文字、表格和图形'])
        for raw in text.splitlines():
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
    while engine.current and start<len(lines):
        stop=start
        size=0
        while stop<len(lines) and stop-start<(9 if uniform else 80) and size<6500:
            size+=len(lines[stop][1])
            stop+=1
        progress(start,len(lines))
        try:
            rows=engine.locate([s for _,s in lines[start:stop]])
            for k,(ty,topic,a) in rows.items():hints[start+k]=(ty,topic,start+a if a else None)
        except Exception as e:
            failed+=1
            error=str(e) if isinstance(e,engine.CloudError) else type(e).__name__
            issues.append([lines[start][0],'AI 分段未完成 · '+error+'，请核对规则提取结果'])
            if '401' in error or '402' in error or '403' in error:break
        start=stop
        if uniform:break
    proposed={v[2] for v in hints.values() if v[2] is not None}
    qs=[]
    keys=[]
    heads=set()
    suspect=set()
    chapter=hint=''
    section=False
    q=key=None
    field='body'
    def newkey(num,txt,owner=None):
        row=dict(num=num,answer=txt,analysis='',file=fid,page=p,chapter=chapter,method='同题标注' if owner else '题号匹配',uncertain=pages[p-1][1]=='OCR')
        keys.append(row)
        if owner:owner['candidates'].append(row)
        return row
    for i,(p,raw) in enumerate(lines):
        s=raw.strip()
        m=NUM.match(s)
        num=m[1] if m else ''
        rest=s[m.end():] if m else s
        ty=kind(s)
        if pages[p-1][1]=='OCR' and re.fullmatch(r'[一二三四五六七八九十]+[、.．].{0,2}',s) and not ty:
            issues.append([p,raw])
            continue
        if CHAP.match(s) and not m:
            chapter=s
            section=False
            hint=''
            q=key=None
            continue
        if re.fullmatch(r'(?:[一二三四五六七八九十]+、)?(?:参考|标准|正确|试题)?答案(?:及解析|汇总|区)?[：:]?',s) and not (
                q and ANS.match(s) and i+1<len(lines) and not NUM.match(lines[i+1][1])):
            section=True
            q=key=None
            continue
        if ty and not m and len(s)<40 and re.fullmatch(r'(?:[一二三四五六七八九十]+[.．、]\s*)?[【\[]?(?:'+'|'.join(TYPE_WORDS)+r')题?[】\]]?\s*(?:[（(].*)?[:：]?',s):
            hint=ty
            q=key=None
            continue
        if section and m and (rest.endswith(('？','?')) or (i+1<len(lines) and OPT.match(lines[i+1][1].strip()))):
            section=False
            issues.append([p,'答案区疑似出现新题 · '+s])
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
        if re.match(r'^(?:知识点|考点)[:：]',s) and q:
            q['topic']=re.split('[:：]',s,1)[1]
            continue
        if not m and i in proposed and q and not key and i not in hints and not OPT.match(s):
            key=newkey(q['num'],raw,q)
            key.update(uncertain=True,method='AI 建议位置')
            field='answer'
            continue
        likely=bool(re.search(r'[？?]$|^(?:请|简述|试述|解释|计算|画出|论述|分析|什么是)|_{3,}',s))
        if m or (not section and not OPT.match(s) and (likely or (i in hints and (not q or key)))):
            heads.add(i)
            key=None
            field='body'
            ai,topic,_=hints.get(i,('','',None))
            q=dict(num=num,body=raw,file=fid,page=p,chapter=chapter,topic=topic,hint=hint,ai=ai,
                   candidates=[],review=not m or pages[p-1][1]=='OCR' or not rest)
            inline=INLINE.search(raw)
            if inline:
                # Display only a masked copy and retain the full original on disk.
                q['original']=raw
                q['body']=INLINE.sub('　',raw)
                for found in INLINE.finditer(raw):
                    a=newkey(num,found[1],q)
                    a.update(method='题干括号内标记',uncertain=True)
                q['review']=True
            qs.append(q)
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

def resolve(q):
    candidates=[c for c in q['candidates'] if c['answer'] or c.get('crop')]
    q.update(answer='',analysis='',source=None,status='暂无标准答案')
    if not candidates:return
    if len({(c['answer'],str(c.get('crop'))) for c in candidates})>1 or any(c['uncertain'] for c in candidates) or q['review']:
        q['status']='答案待确认'
        return
    c=candidates[0]
    q.update(answer=c['answer'],analysis=c['analysis'],source=c,status='已确认')

