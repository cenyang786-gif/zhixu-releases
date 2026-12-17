"""Offline import, prompt and update regressions. No user data or network."""
import os,sys,tempfile,unittest,io,zipfile,hashlib
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ['PYTHON_DOTENV_DISABLED']='1'
for key in ('STUDY_AI_DPAPI','AI_KEY','DEEPSEEK_API_KEY'):os.environ.pop(key,None)
import docx,engine,extract,grade,updates,word_import

def parse(text,mode='文本'):
    report=extract.parse([(text,mode)],1)
    for q in report['questions']:extract.resolve(q)
    return report

class ImportTests(unittest.TestCase):
    def test_unnumbered(self):
        rows=parse('单选题\n第一项是\nA.甲 B.乙\n答案：B\n第二项是\nA.丙 B.丁\n答案：A')['questions']
        self.assertEqual([r['answer'] for r in rows],['B','A'])
        self.assertNotIn('第二',rows[0]['body'])

    def test_parenthesized(self):
        for body in ['1. 任选（B） （A）甲 （B）乙','1. 任选（B）\n(A)甲\n(B)乙','1. 任选\n正确的为（B）\nA.甲 B.乙']:
            with self.subTest(body=body):
                q,=parse(body)['questions']
                self.assertEqual(q['answer'],'B')
                self.assertEqual(grade.grade(q,'B')['score'],100)
                self.assertIn('（　）',q['body'])

    def test_no_leak(self):
        a,b=parse('第一项是\nA.甲 B.乙\n第二项是\nA.丙 B.丁\n答案：B')['questions']
        self.assertFalse(a['candidates'])
        self.assertEqual(b['answer'],'B')
        self.assertEqual(parse('1.第一题（B）\nA.甲 B.乙\n答案：A')['questions'][0]['status'],'答案待确认')
        self.assertEqual(parse('1.第一题（B）\nA.甲 B.乙','OCR')['questions'][0]['status'],'答案待确认')

    def test_wrapped(self):
        q,=parse('1.以下说法中，\n哪一项正确？\nA.甲 B.乙\n答案：B')['questions']
        self.assertEqual(q['answer'],'B')
        self.assertIn('哪一项正确',q['body'])
        q,=parse('1.以下说法中，正确的是 答案：B\nA.甲\nB.乙')['questions']
        self.assertEqual(q['answer'],'B')
        self.assertIn('A.甲',q['body'])
        q,=parse('1.选择\n（A）甲（B）乙\n答案：乙')['questions']
        self.assertEqual(grade.grade(q,'B')['score'],100)

    def test_broken_options(self):
        for labels in ['A.甲 B.乙 D.丁','A.甲 B.乙 B.丙','A.甲 C.丙','A.甲 B.']:
            q,=parse('单选题\n1.选择\n'+labels+'\n答案：A')['questions']
            self.assertEqual(q['status'],'答案待确认')

    def test_keys(self):
        report=parse('单选题\n1.第一题\nA.甲 B.乙\n2.第二题\nA.丙 B.丁\n参考答案：1.B 2.A')
        self.assertEqual([(a['num'],a['answer']) for a in report['keys']],[('1','B'),('2','A')])
        self.assertEqual(len(report['questions']),2)

    def test_model_boundaries(self):
        # The model points the first answer at an unlabelled line in question 2.
        with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'ask',return_value={'questions':[[1,'简答题','',3],[2,'简答题','',0]]}):
            one,two=parse('1.简述甲\n2.简述乙\n第二题的补充条件')['questions']
            self.assertFalse(one['candidates'] or two['candidates'])
            self.assertIn('补充条件',two['body'])

    def test_overlap(self):
        text='前言\n'*78+'1.第一项是\nA.甲\nB.乙\n答案：A\n2.第二项是\nA.丙 B.丁\n答案：B'
        with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'ask',side_effect=[{'questions':[[79,'单项选择题','',0]]},{'questions':[[7,'单项选择题','第一项',10],[11,'单项选择题','',13]]}]) as ask:
            report=parse(text)
            self.assertEqual(ask.call_count,2)
            self.assertEqual(report['ai'],2)
            self.assertEqual([q['answer'] for q in report['questions']],['A','B'])
            self.assertEqual(report['questions'][0]['topic'],'第一项')

    def test_failed_ai(self):
        with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'ask',side_effect=engine.CloudError('offline')):
            report=parse('1.第一题\nA.甲 B.乙\n答案：A')
            self.assertEqual(report['failed'],1)
            self.assertEqual(report['questions'][0]['answer'],'A')

    def test_missing_template(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(engine,'PROMPT_ROOT',Path(tmp)),patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'call') as call:
            engine._template.cache_clear()
            report=parse('1.第一题\nA.甲 B.乙\n答案：B\n'+'补充\n'*90)
            self.assertEqual(report['failed'],1)
            self.assertIn('extraction/locate',report['issues'][0][1])
            call.assert_not_called()

    def test_uniform(self):
        text='判断题\n'+'\n'.join(f'{n}.测试描述。\n答案：正确' for n in range(1,151))
        with patch.object(engine,'current',{'model':'mock'}),patch.object(engine,'ask',return_value={'questions':[]}) as ask:
            rows=parse(text)['questions']
            self.assertEqual(ask.call_count,1)
            self.assertEqual(len(rows),150)
            self.assertTrue(all(q['status']=='已确认' for q in rows))

    def test_docx(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test.docx'
            doc=docx.Document()
            text='单选题\n1.甲 （A）一 （B）二\n答案：B\n2.乙\nA.甲 B.乙\n答案：A'
            for line in text.splitlines():doc.add_paragraph(line)
            doc.save(path)
            rows=word_import.structured(path,[(text,'文本')],1)['questions']
            for row in rows:extract.resolve(row)
            self.assertEqual([r['answer'] for r in rows],['B','A'])

    def test_prompts(self):
        with patch.object(engine,'ask',return_value={'questions':[]}) as ask:
            engine.generate_from_notes('测试',max_count=3)
            self.assertIn('最多 3 个',ask.call_args.args[0])
            engine.generate_from_points([])
            self.assertIn('"id":0',ask.call_args.args[0])
            engine.locate(['测试'])
            self.assertIn('、'.join(engine.TYPES),ask.call_args.args[0])
            engine.critique(dict(type='简答题',body='甲',answer='乙',analysis=''),'丙')
            self.assertIn('按语义宽松批改',ask.call_args.args[0])
        with self.assertRaises(engine.PromptError):engine.load_prompt('extraction/locate')
        with self.assertRaises(engine.PromptError):engine.load_prompt('../engine')

    def test_patch(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for name in ('app.py','static/app.js','static/index.html','engine.py'):z.write(ROOT/name,name)
            for path in (ROOT/'static').glob('prompt_*.txt'):z.write(path,path.relative_to(ROOT).as_posix())
        blob=buf.getvalue()
        files=updates.validate(dict(size=len(blob),sha256=hashlib.sha256(blob).hexdigest()),blob)
        self.assertIn('static/prompt_extraction_locate.txt',files)
        self.assertFalse(updates.allowed('prompts/../x.md'))

if __name__=='__main__':unittest.main()
