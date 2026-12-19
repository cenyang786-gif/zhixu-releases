"""Run the previous release's updater on disposable records, then start the new desktop."""
import subprocess,tempfile,zipfile,os,sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
target=json.loads((root/'update-channel.json').read_text())['version']
previous=next((arg.split('=',1)[1] for arg in sys.argv[1:] if arg.startswith('--from=')),None)
if previous is None:
    previous=next(('1.3.'+arg[len('--from-13'):] for arg in sys.argv[1:]
                   if arg.startswith('--from-13') and arg[len('--from-13'):].isdigit()),'1.3.2')
assert len(previous.split('.'))==3 and all(n.isdigit() for n in previous.split('.'))
assert tuple(map(int,previous.split('.')))<tuple(map(int,target.split('.')))
with tempfile.TemporaryDirectory() as work:
    with zipfile.ZipFile(root/f'dist/知序刷题-{previous}-Windows-x64.zip') as z:z.extractall(work)
    place=Path(work)/'知序刷题'
    env={k:v for k,v in os.environ.items() if not k.startswith(('STUDY_', 'PYTHON')) and k not in ('PORT','AI_KEY','DEEPSEEK_API_KEY')}
    env.update(PYTHONUTF8='1',PYTHON_DOTENV_DISABLED='1')
    def run(*args):
        proc=subprocess.run(args,env=env,capture_output=True,timeout=100,cwd=place,creationflags=subprocess.CREATE_NO_WINDOW)
        print(proc.stdout.decode('utf8','replace'),end='')
        if proc.returncode:
            print(proc.stderr.decode('utf8','replace')[-1200:])
            raise AssertionError('upgrade failed')
    python=place/'runtime/python/python.exe'
    run(python,'-s','-B','-c',"""
import sys,storage as s,updates,json
from pathlib import Path
from unittest.mock import patch
s.init()
with s.db(True) as c:
    b=s.put(c,'banks',name='验证',time=1)
    f=s.put(c,'files',b=b,name='原件.txt',path='原件.txt',state='已核对',subject='计算机',checked=1)
    q=s.put(c,'questions',b=b,f=f,fav=1,focus=1,master=1,streak=3,data=s.dump(dict(type='判断题',file=f,page=1,num='1',body='内容',answer='正确',chapter='',topic='',status='已确认',analysis='',source=dict(file=f,page=1))))
    r=s.put(c,'runs',b=b,mode='顺序全量',started=1,done=2,subject='计算机',deadline=0)
    s.put(c,'items',q=q,r=r,n=0,at=2,result=s.dump(dict(score=100)),draft=s.dump('正确'))
Path('data/原件.txt').write_text('sample')
Path('.env').write_text('SAMPLE=keep')
def mirror(url,limit):
    if url.endswith('/latest'):return json.dumps(dict(tag_name='v'+sys.argv[3])).encode()
    return (Path(sys.argv[1])/url.split('/')[-1]).read_bytes()
def test():
    v=updates.request_update(dict(action='check'))
    print('Check',v['latest'],v['source'],v['size'],v['full'])
    assert v['latest']==sys.argv[3] and not v['full'] and v['newer']
    assert updates.request_update(dict(action='download',version=v['latest']))['pending']
if sys.argv[2]=='live':test()
else:
    with patch.object(updates,'read_url',mirror),patch.object(updates,'fetch',side_effect=AssertionError):
        test()
""",root/'dist/GitHub','live' if '--live' in sys.argv else 'offline',target)
    run(place/'知序刷题.exe','--smoke')
    smoke=(place/'desktop-test.log').read_text('utf-8-sig')
    assert smoke.startswith('PASS'),smoke[:250]
    run(python,'-s','-B','-c',"""
import updates,engine,storage as s,sys
from pathlib import Path
assert updates.config()['version']==sys.argv[1]
assert not Path('.zhixu-pending').exists()
assert s.diagnostics.log_path() and Path(s.diagnostics.log_path()).is_file()
assert '连续选项组' in engine.load_prompt('extraction/locate',question_types='单选')
assert Path('data/原件.txt').read_text()=='sample' and Path('.env').read_text()=='SAMPLE=keep'
with s.db() as c:
    q=s.listing(c)[0]
    assert q['master']==q['fav']==q['focus']==q['correct']==1 and q['streak']==3
    assert not c.execute('pragma foreign_key_check').fetchall()
print('PASS upgrade to latest desktop restart, question, attempt, flags, settings, document and prompt')
""",target)
