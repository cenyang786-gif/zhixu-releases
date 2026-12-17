"""Exercise the overwrite instructions against a clean 1.1 test installation."""
import os,subprocess,zipfile,shutil,tempfile,sqlite3,json,uuid,base64
from pathlib import Path
import win32crypt
root=Path(__file__).resolve().parents[1]
old=root/'tests'/'unpacked'/'知序刷题'
with tempfile.TemporaryDirectory(prefix='zhixu-upgrade-') as new:
    place=Path(new)/'知序刷题'
    shutil.copytree(old,place)
    data=place/'data'
    db=data/'study.sqlite3'
    conn=sqlite3.connect(db)
    assert not conn.execute('select count(*) from files').fetchone()[0]
    assert 'subject' not in [row[1] for row in conn.execute('pragma table_info(files)')]
    credential=uuid.uuid4().hex
    payload={'key':credential,'url':'https://example.invalid/v1/chat/completions','model':'sample','protocol':'chat','vision':False}
    encrypted=win32crypt.CryptProtectData(json.dumps(payload).encode(),'Zhixu',None,None,None,1)
    config="STUDY_AI_DPAPI='"+base64.b64encode(encrypted).decode()+"'\n"
    (place/'.env').write_text(config)
    conn.execute("insert into banks values(1,'期末复习',1)")
    for i,name in enumerate(['虚拟化单选','虚拟化多选','软件工程','软件体系结构'],1):
        title='1. 测试题'
        (data/f'{i}.txt').write_text(title,encoding='utf8')
        conn.execute('insert into files(id,b,name,path,state,report) values (?,1,?,?,?,?)',(i,name+'.txt',f'{i}.txt','待核对','{}'))
        conn.execute("insert into pages values(?,?,?,?)",(i,1,title,'文本'))
        q=json.dumps(dict(file=i,num='1',page=1,type='判断题',body=title,candidates=[],review=True,chapter='',topic='',status='暂无标准答案'))
        conn.execute("insert into questions(id,b,f,data,fav) values (?,1,?,?,1)",(i,i,q))
    conn.execute("insert into runs(id,b,mode,started,deadline) values(1,1,'顺序全量',100,0)")
    conn.execute("insert into items(r,n,q,at,result) values(1,0,2,100,?)",(json.dumps(dict(score=100)),))
    conn.commit()
    conn.close()
    with zipfile.ZipFile(root/'dist/知序刷题-Windows-x64.zip') as package:
        assert package.testzip()==None
        assert not [x for x in package.namelist() if x.endswith(('/.env','.sqlite3','.gguf','.onnx','.log')) or '/data/' in x]
        package.extractall(new)
    assert (place/'.env').read_text()==config
    assert (data/'1.txt').read_text(encoding='utf8')==title
    report=place/'desktop-test.log'
    report.write_text('')
    env={k:v for k,v in os.environ.items() if k not in ('STUDY_DATA','STUDY_AI_DPAPI','PYTHON_DOTENV_DISABLED','STUDY_WINDOW','DEEPSEEK_API_KEY','AI_KEY')}
    si=subprocess.STARTUPINFO()
    si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow=0
    subprocess.run([str(place/'知序刷题.exe'),'--smoke'],cwd=place,env=env,startupinfo=si,timeout=35,check=True)
    message=report.read_text(encoding='utf-8-sig')
    print(message)
    assert 'PASS' in message and 'questions\\":4' in message
    conn=sqlite3.connect(db)
    assert conn.execute('select subject from files order by id').fetchall()==[('虚拟化',),('虚拟化',),('软件工程',),('软件体系结构',)]
    assert conn.execute('select subject from runs').fetchone()[0]=='虚拟化'
    assert conn.execute('select sum(fav) from questions').fetchone()[0]==4
    assert conn.execute("select json_extract(result,'$.score') from items").fetchone()[0]==100
    assert not conn.execute('pragma foreign_key_check').fetchall()
    conn.close()
    assert list((data/'backups').glob('before-subjects-*.sqlite3'))
    subprocess.run([str(place/'runtime/python/python.exe'),'-s','-B','-c','import engine;assert engine.current["model"]=="sample"'],env=env,cwd=place,check=True)
    print('Windows archive update: preserved original documents, subject separation, history, favorites and encrypted connection settings.')
