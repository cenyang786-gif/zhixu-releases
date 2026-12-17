import re,unicodedata
import engine
from engine import TYPES
from extract import question_options,selection_letters,truth_value

def normalize(s):
    return re.sub(r'[\s，,、；;。！？!?“”"‘’：:（）()]','',unicodedata.normalize('NFKC',s)).rstrip('.')
def blanks(s):
    return max(1,len(re.findall(r'_{2,}|＿{2,}|[(（]\s*[)）]',s)))

def split_blanks(answer,n):
    if n==1:return [answer]
    # Ignore separators inside a parenthetical alias or explanation.
    parts=re.split(r'([（(][^()（）]*[）)])',answer)
    for sep in [r'[;；\n]',r'[;；\n，,、]',r'[;；\n，,、]|与|和|以及|及',r'\s+']:
        rows=['']
        for i,part in enumerate(parts):
            pieces=[part] if i%2 else re.split(sep,part)
            rows[-1]+=pieces[0]
            rows.extend(pieces[1:])
        if len(rows)==n and all(v.strip() for v in rows):
            return [v.strip() for v in rows]
    return []

def accepts(value,ref):
    actual=normalize(str(value))
    if not actual:return False
    if actual==normalize(ref):return True
    for option in re.split(r'\||或|／|(?<!\d)/(?!\d)',ref):
        if actual==normalize(option):return True
        pair=re.fullmatch(r'([^()（）]+?)\s*[（(]([^()（）]+)[）)]\s*[。.]?',option.strip())
        if not pair:continue
        if actual==normalize(pair[1]):return True
        alias=pair[2].strip()
        if len(alias)<=32 and not re.search(r'[，。；：,;:]|^(?:如|例如|包括|不含|含|注意|指的是)',alias):
            if actual==normalize(re.sub(r'^(?:又称为?|也称为?|即|简称)','',alias)):return True
    return False

def choice_key(text, opts):
    s=unicodedata.normalize('NFKC',str(text)).strip()
    s=re.sub(r'^(?:正确答案|参考答案|标准答案|答案|选项|选择|选)\s*[:：]?\s*','',s)
    key=selection_letters(s)
    if key:return key
    matches=[]
    for letter,label in opts:
        value=re.sub(r'^[\[(【]?\s*[A-H]\s*[.、:)\]】]?\s*','',unicodedata.normalize('NFKC',label))
        if normalize(value) and normalize(s) in (normalize(value),normalize(label),normalize(letter+value)):
            matches.append(letter)
    return matches[0] if len(matches)==1 else ''

def grade(q,user,pics=()):
    def neutral(note):return dict(score=None,note=note)
    if q['status']!='已确认':return neutral(q['status'])
    ans=q['answer']
    ty=TYPES.index(q['type'])
    if ty==9 or q['source'].get('crop') or (q['source'].get('image') and not ans):
        if pics and engine.current.get('vision'):
            try:
                result=engine.critique(q,engine.load_prompt('grading/drawing'),pics)
                if result:return result
            except Exception:pass
        return neutral("图形需对照原图自评")
    if not ans:return neutral("暂无标准答案")
    if ty<2:
        opts=question_options(q)
        ref=choice_key(ans,opts)
        if not re.fullmatch('[A-H]+',ref) or (ty==0 and len(ref)!=1):return neutral("答案格式需核对")
        if not set(ref)<=set(a for a,b in opts):return neutral("选项不完整，请核对")
        correct=ref==choice_key(user or '',opts)
    elif ty==2:
        if truth_value(ans) is None:return neutral('判断题答案格式需核对')
        correct=truth_value(ans)==truth_value(user)
    elif ty==3:
        n=blanks(q['body'])
        refs=split_blanks(ans,n)
        if not refs:return neutral('空格数量与答案数量不符')
        if not isinstance(user,list):user=[user]
        checks=[i<len(user) and accepts(user[i],v) for i,v in enumerate(refs)]
        return dict(score=round(sum(checks)*100/n),checks=checks,note='按空计分')
    else:
        if not user:return neutral('未作答')
        if ans.strip()==str(user).strip():return dict(score=100,note='与原文一致')
        if not engine.current:return neutral("请先连接 AI，或对照原文自评")
        try:
            result=engine.critique(q,user)
            if result:return result
        except engine.CloudError as error:return neutral(str(error))
        except Exception:pass
        return neutral('AI 暂无法可靠判断，请对照原文自评')
    return dict(score=100 if correct else 0,note='按原文自动核对')

