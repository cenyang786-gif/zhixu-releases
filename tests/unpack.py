from pathlib import Path
from zipfile import ZipFile
from tempfile import mkdtemp
import subprocess,sys,os
root=Path(mkdtemp(prefix="StudyQA-"))
with ZipFile('dist/知序刷题-Windows-x64.zip') as z:
    paths=z.namelist()
    assert not any('/data/' in s or s.endswith('/.env') or s.endswith('.sqlite3') or s.endswith('.log') for s in paths)
    print(len(paths),root)
    z.extractall(root)
cwd=root/'知序刷题'
os.environ['PORT']='8767'
os.environ['PYTHONUTF8']='1'
os.environ.pop('STUDY_DATA',None)
print(cwd)
subprocess.run([str(cwd/'runtime/python/python.exe'),'-s','-B','-u','app.py'],cwd=cwd,check=True)
