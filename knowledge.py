"""Detect pure knowledge points and generate traceable practice questions."""
import re, traceback
import engine, extract, grade
from engine import TYPES

GEN_TYPES = {TYPES[0], TYPES[1], TYPES[2], TYPES[3], TYPES[5]}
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
    clean = strip_num(body)
    if len(clean) < 8:
        return False
    if PROMPT_START.search(clean) or QUESTION_CUE.search(clean):
        return False
    return True


def validate_generated(item, fallback_knowledge=''):
    if not isinstance(item, dict):
        return None
    ty = item.get('type')
    if ty not in GEN_TYPES:
        return None
    body = str(item.get('body') or '').strip()
    ans = str(item.get('answer') or '').strip()
    if not body or not ans:
        return None
    if ty == TYPES[0]:
        opts = extract.options(body)
        letters = re.sub(r'[^A-H]', '', ans.upper())
        if len(opts) < 2 or len(letters) != 1 or letters not in {o[0] for o in opts}:
            return None
        ans = letters
    elif ty == TYPES[1]:
        opts = extract.options(body)
        letters = ''.join(sorted(set(re.sub(r'[^A-H]', '', ans.upper()))))
        if len(opts) < 2 or len(letters) < 2 or not set(letters) <= {o[0] for o in opts}:
            return None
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
    chapter = ''
    buf = []
    size = 0
    start_page = 1

    def flush():
        nonlocal buf, size
        text = '\n'.join(buf).strip()
        if len(re.sub(r'\s+', '', text)) >= 40:
            chunks.append((start_page, chapter, text))
        buf = []
        size = 0

    for p, (text, _) in enumerate(pages, 1):
        for raw in text.splitlines():
            s = raw.strip()
            if not s:
                continue
            if extract.CHAP.match(s) and len(s) < 40:
                if buf:
                    flush()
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
                pref = q['type'] if q.get('type') in (TYPES[0], TYPES[2], TYPES[3], TYPES[5]) else ''
                items.append(dict(id=local_id, chapter=q.get('chapter', ''), 期望题型=pref, 原文知识点=strip_num(q['body'])))
            try:
                rows = engine.generate_from_points(items, subject=subject)
            except Exception as e:
                traceback.print_exc()
                issues.append([qs[batch_idx[0]]['page'], f'知识点出题失败 · {e}'])
                continue
            by_id = {}
            for row in rows:
                if isinstance(row, dict) and type(row.get('id')) is int:
                    by_id[row['id']] = row
            for local_id, qi in enumerate(batch_idx):
                row = by_id.get(local_id)
                if not row:
                    continue
                q = qs[qi]
                orig = strip_num(q['body'])
                gen = validate_generated(row, fallback_knowledge=orig)
                if not gen:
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
        for idx, (page, chapter, text) in enumerate(chunks, 1):
            progress(f'知识点出题 · 第 {idx} / {len(chunks)} 段')
            try:
                rows = engine.generate_from_notes(text, chapter=chapter, subject=subject, max_count=5)
            except Exception as e:
                traceback.print_exc()
                issues.append([page, f'知识点出题失败 · {e}'])
                continue
            for row in rows:
                gen = validate_generated(row, fallback_knowledge=text[:200])
                if not gen:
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
