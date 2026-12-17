import re,unicodedata
import engine
from engine import TYPES
from extract import options

def normalize(s):
    return re.sub(r'[\s，,、；;。！？!?“”"‘’：:（）()]','',unicodedata.normalize('NFKC',s)).rstrip('.')
def blanks(s):
    return max(1,len(re.findall(r'_{2,}|＿{2,}|[(（]\s*[)）]',s)))

def grade(q,user,pics=()):
    def neutral(note):return dict(score=None,note=note)
    if q['status']!='已确认':return neutral(q['status'])
    ans=q['answer']
    ty=TYPES.index(q['type'])
    if ty==9 or q['source'].get('crop'):
        if pics and engine.current.get('vision'):
            try:
                result=engine.critique(q,'图一为标准图，图二为作答。',pics)
                if result:return result
            except Exception:pass
        return neutral("图形需对照原图自评")
    if not ans:return neutral("暂无标准答案")
    if ty<2:
        def letters(s):return ''.join(sorted(set(normalize(s).upper())))
        ref=letters(ans)
        if not re.fullmatch('[A-H]+',ref) or (ty==0 and len(ref)!=1):return neutral("答案格式需核对")
        if not set(ref)<=set(a for a,b in options(q['body'])):return neutral("选项不完整，请核对")
        correct=ref==letters(str(user or ''))
    elif ty==2:
        def flag(s):
            s=normalize(s).lower()
            if s in ['对','正确','是','true','t','√','✓','✔']:return True
            if s in ['错','错误','否','false','f','×','✗','✘','x']:return False
        if flag(ans) is None:return neutral('判断题答案格式需核对')
        correct=flag(ans)==flag(str(user))
    elif ty==3:
        n=blanks(q['body'])
        refs=[ans]
        if n>1:
            refs=re.split(r'[;；\n]|[，,、]',ans)
            if len(refs)!=n:refs=ans.split()
            if len(refs)!=n:return neutral('空格数量与答案数量不符')
        checks=[i<len(user) and normalize(str(user[i])) in [normalize(a) for a in re.split(r'\||或|／|(?<!\d)/(?!\d)',v) if normalize(a)] for i,v in enumerate(refs)]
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

