"""Detect pure knowledge points and generate traceable practice questions."""
import re, traceback
import engine, extract, grade
from engine import TYPES

GEN_TYPES = set(TYPES[:-1])
PROMPT_START = re.compile(
    r'^(?:请|试|简述|试述|简答|解释|名词解释|计算|求解|画出|画图|绘制|作图|论述|试论|分析|编程|编写|写出|对比|比较|列举|说明|阐述|设计|什么是|为什么|如何|怎样|哪些)'
)
QUESTION_CUE = re.compile(
    r'[？?]$|(?:不包括|正确的是|错误的是|以下哪|下列哪|下列说法|哪一项|哪一种|属于|不属于)\s*[：:。.]?$'
)
LEAD_NUM = re.compile(r'^(?:[（(]\s*\d+\s*[）)]|\d+\s*[.．、)）:：])\s*')


def strip_num(text):
    return LEAD_NUM.sub('', (text or '').strip()).strip()


def is_knowledge_statement(q):
    if q.get('candidates') or q.get('crop') or q.get('generated'):
        return False
    body = (q.get('body') or '').strip()
    if not body or extract.options(body) or re.search(r'_{2,}|＿{2,}|[（(]\s*[)）]', body):
        return False
    if q.get('knowledge_point'):return True
    clean = strip_num(body)
    if len(clean) < 8:
        return False
    if PROMPT_START.search(clean) or QUESTION_CUE.search(clean):
        return False
    return True


def validate_generated(item, fallback_knowledge='', expected='', anchors=()):
    if not isinstance(item, dict):
        return None
    ty = item.get('type')
    if ty not in GEN_TYPES or (expected and ty!=expected):
        return None
    body = str(item.get('body') or '').strip()
    ans = str(item.get('answer') or '').strip()
    if not body or not ans:
        return None
    declared = extract.declared_type(body)
    if (declared and declared!=ty) or extract.ANS.search(body):return None
    if ty in TYPES[:2]:
        opts = extract.options(body)
        letters = extract.selection_letters(ans)
        if (not extract.option_sequence_valid(body) or len(opts)!=4 or not letters or
                (ty==TYPES[0]) != (len(letters)==1) or not set(letters) <= {o[0] for o in opts}
                or extract.stem_marks(body)):return None
        _,values=extract.option_fields({'body':body})
        if len(set(map(grade.normalize,values)))!=len(values):return None
        if anchors and {grade.normalize(a) for a in anchors}!={grade.normalize(values[ord(k)-65]) for k in letters}:return None
        ans = letters
    elif ty == TYPES[2]:
        body = re.sub(r'\s*[（(]\s*(?:正确|错误|对|错|√|×|✓|✗)\s*[）)]\s*$', '', body)
        body = re.sub(r'\s*[√×✓✗]\s*$', '', body).strip()
        norm = grade.normalize(ans).lower()
        if norm in ('对', '正确', '是', 'true', 't', '√', '✓', '✔'):
            ans = '正确'
        elif norm in ('错', '错误', '否', 'false', 'f', '×', '✗', '✘', 'x'):
            ans = '错误'
        else:
            return None
    elif ty == TYPES[3]:
        body = re.sub(r'_{2,}|＿{2,}', '____', body)
        if '____' not in body:
            return None
        n = grade.blanks(body)
        if n > 1:
            parts = [p.strip() for p in re.split(r'[;；\n]', ans) if p.strip()]
            if len(parts) != n:
                parts = [p.strip() for p in re.split(r'[;；\n]|[，,、]', ans) if p.strip()]
            if len(parts) != n:
                return None
            ans = '；'.join(parts)
    topic = str(item.get('topic') or '').strip().strip('《》【】[]「」""\'\'')[:32]
    knowledge = str(item.get('knowledge') or '').strip() or fallback_knowledge
    if not topic and knowledge:
        topic = strip_num(knowledge)[:18]
    analysis = str(item.get('analysis') or '').strip()
    return dict(type=ty, body=body, answer=ans, topic=topic, knowledge=knowledge, analysis=analysis)


def build_note_chunks(pages, max_chars=1400, max_chunks=12):
    chunks = []
    chapter = expected = ''
    buf = []
    size = 0
    start_page = 1

    def flush():
        nonlocal buf, size
        text = '\n'.join(buf).strip()
        if len(re.sub(r'\s+', '', text)) >= (6 if expected else 40):
            chunks.append((start_page, chapter, text, expected))
        buf = []
        size = 0

    for p, (text, mode) in enumerate(pages, 1):
        if mode.startswith('工作表 '):
            flush()
            expected=extract.heading_type(mode[4:])
        for raw in extract.clean_page(text,p,mode).splitlines():
            s = raw.strip()
            if not s:
                continue
            heading=extract.heading_type(s)
            tag=extract.declared_type(s)
            if heading or tag:
                flush()
                expected=heading or tag
                if heading:continue
            if extract.CHAP.match(s) and len(s) < 40:
                if buf:
                    flush()
                expected=''
                chapter = s
                start_page = p
                continue
            if not buf:
                start_page = p
            if size + len(s) > max_chars and buf:
                flush()
                start_page = p
            buf.append(s)
            size += len(s) + 1
            if len(chunks) >= max_chunks:
                return chunks
    if buf and len(chunks) < max_chunks:
        flush()
    return chunks


def enrich_questions(qs, pages, fid, subject='', progress=lambda *_: None):
    """Turn pure knowledge points into traceable questions with standard answers."""
    if not engine.current:
        return 0, []
    generated_count = 0
    issues = []

    # Case 1: Declarative knowledge-point entries inside a mixed document.
    targets = [i for i, q in enumerate(qs) if is_knowledge_statement(q)]
    if targets:
        batch_size = 8
        for offset in range(0, len(targets), batch_size):
            batch_idx = targets[offset:offset + batch_size]
            progress(f'知识点出题 · 第 {offset + 1}–{offset + len(batch_idx)} / {len(targets)} 条')
            items = []
            for local_id, qi in enumerate(batch_idx):
                q = qs[qi]
                pref = q.get('declared') or (q.get('type') if q.get('type') in GEN_TYPES else '')
                items.append(dict(id=local_id, chapter=q.get('chapter', ''), 期望题型=pref, 原文知识点=strip_num(q['body']),原文正确选项=q.get('anchor',[])))
            try:
                rows = engine.generate_from_points(items, subject=subject)
            except Exception as e:
                traceback.print_exc()
                issues.append([qs[batch_idx[0]]['page'], f'知识点出题失败 · {e}'])
                continue
            def validated(rows, pending):
                results={}
                for item in pending:
                    local_id=item['id']
                    found=[r for r in rows if isinstance(r,dict) and type(r.get('id')) is int and r['id']==local_id]
                    if len(found)!=1:continue
                    gen=validate_generated(found[0],item['原文知识点'],item['期望题型'],item['原文正确选项'])
                    if gen:results[local_id]=gen
                return results
            valid=validated(rows,items)
            retry=[it for it in items if it['id'] not in valid and it['期望题型']]
            if retry:
                try:valid.update(validated(engine.generate_from_points(retry,subject=subject),retry))
                except Exception:pass
            for local_id, qi in enumerate(batch_idx):
                q=qs[qi]
                orig=strip_num(q['body'])
                gen=valid.get(local_id)
                if not gen:
                    q['review']=True
                    issues.append([q['page'],'知识点题型、选项或答案未通过校验，已保留原文 · '+orig[:38]])
                    continue
                q['body'] = gen['body']
                q['type'] = gen['type']
                q['topic'] = gen['topic']
                q['generated'] = True
                q['knowledge_source'] = orig
                q['review'] = False
                q['candidates'] = [dict(
                    num=q.get('num', ''),
                    answer=gen['answer'],
                    analysis=gen['analysis'],
                    file=fid,
                    page=q['page'],
                    chapter=q.get('chapter', ''),
                    method='知识点出题',
                    uncertain=False,
                )]
                generated_count += 1
        return generated_count, issues

    # Case 2: Pure knowledge-notes document where no questions were extracted at all.
    if not qs:
        chunks = build_note_chunks(pages)
        for idx, (page, chapter, text, expected) in enumerate(chunks, 1):
            progress(f'知识点出题 · 第 {idx} / {len(chunks)} 段')
            try:
                rows = engine.generate_from_notes(text, chapter=chapter, subject=subject, max_count=5,expected=expected)
            except Exception as e:
                traceback.print_exc()
                issues.append([page, f'知识点出题失败 · {e}'])
                continue
            for row in rows:
                gen = validate_generated(row, fallback_knowledge=text[:200],expected=expected)
                if not gen or gen['knowledge'] not in text:
                    issues.append([page,'生成题未通过题型或原文校验，已跳过'])
                    continue
                cand = dict(
                    num='',
                    answer=gen['answer'],
                    analysis=gen['analysis'],
                    file=fid,
                    page=page,
                    chapter=chapter,
                    method='知识点出题',
                    uncertain=False,
                )
                qs.append(dict(
                    num='',
                    body=gen['body'],
                    file=fid,
                    page=page,
                    chapter=chapter,
                    topic=gen['topic'],
                    type=gen['type'],
                    generated=True,
                    knowledge_source=gen['knowledge'],
                    candidates=[cand],
                    review=False,
                ))
                generated_count += 1
    return generated_count, issues
