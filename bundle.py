"""Build a clean portable Windows distribution using allowlisted runtime files."""
import sys,shutil,zipfile,hashlib,subprocess,os
from pathlib import Path
from importlib.metadata import distribution
home=Path(sys.base_prefix)
root=Path("dist/知序刷题")
py=root/'runtime/python'
site=py/'Lib/site-packages'
site.mkdir(parents=True,exist_ok=True)
allowlist=set()
def copy(a,b):
    allowlist.add(b)
    b.parent.mkdir(parents=True,exist_ok=True)
    if b.exists() and b.is_relative_to(py) and a.stat().st_size==b.stat().st_size and a.stat().st_mtime_ns<=b.stat().st_mtime_ns:return
    shutil.copy2(a,b)
def tree(a,b):
    for path in a.rglob('*'):
        rel=path.relative_to(a)
        if path.is_file() and not {'__pycache__','site-packages','test','tests','idlelib','ensurepip','tkinter'}.intersection(rel.parts) and path.suffix!='.pyc':
            copy(path,b/rel)
for name in ['python.exe','python3.dll','python313.dll','vcruntime140_1.dll','vcruntime140.dll','LICENSE.txt']:copy(home/name,py/name)
tree(home/'Lib',py/'Lib')
tree(home/'DLLs',py/'DLLs')
names="""Flask waitress requests python-dotenv PyMuPDF pywin32 python-docx python-pptx openpyxl xlrd pillow
itsdangerous markupsafe jinja2 werkzeug click blinker colorama et_xmlfile certifi charset-normalizer urllib3 idna typing-extensions
lxml XlsxWriter ecdsa six """.split()
manifest=[]
allowlist.add(root/'DEPENDENCIES.txt')
for name in names:
    dist=distribution(name)
    manifest.append(f'{name} {dist.version}')
    for rel in dist.files:
        if '..' in rel.parts or str(rel).endswith('.pyc') or '__pycache__' in rel.parts or str(rel).endswith('direct_url.json'):continue
        path=Path(dist.locate_file(rel))
        if path.is_file():copy(path,site/rel)
(root/'DEPENDENCIES.txt').write_text('\n'.join(manifest),encoding='utf8')
tree(Path('static'),root/'static')
for name in ['lucide-LICENSE.txt']:copy(Path('runtime')/name,root/'runtime'/name)
for name in ['app.py','updates.py','update-channel.json','subjects.py','engine.py','documents.py','extract.py','grade.py','storage.py','office.py','launch.py','启动知序.cmd','requirements.txt','.env.example','使用说明.txt','word_import.py','knowledge.py','知序刷题.exe','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll','desktop/WebView2-LICENSE.txt','desktop/Program.cs','desktop/app.ico','bundle.py']:
    # Legacy clients only permit known Python filenames in signed patches.
    # Ship diagnostics in updates.py in BOTH distributions. Keep the module
    # separate in the source tree for development and standalone tests.
    if name=='updates.py':
        source=Path(name).read_text('utf8')
        assert source.count('\nimport diagnostics\n')==1
        support=Path('diagnostics.py').read_text('utf8')
        source=source.replace('\nimport diagnostics\n','\n'+support+'\nimport sys\ndiagnostics=sys.modules[__name__]\n')
        compile(source,name,'exec')
        (root/name).write_text(source,encoding='utf8')
        allowlist.add(root/name)
    elif name=='知序刷题.exe' and '--build-exe' in sys.argv:
        compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([str(compiler),'/nologo','/codepage:65001','/target:winexe','/platform:x64',
                        '/optimize+',r'/win32icon:desktop\app.ico','/reference:Microsoft.Web.WebView2.Core.dll',
                        '/reference:Microsoft.Web.WebView2.WinForms.dll','/out:'+str(root/name),r'desktop\Program.cs'],check=True)
        allowlist.add(root/name)
    else:
        copy(Path(name),root/name)
if '--zip' in sys.argv:
    target=root.parent/'知序刷题-Windows-x64.zip'
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for path in sorted(allowlist):
            rel=path.relative_to(root)
            if path.is_file() and not {'__pycache__','data','tests','.env','.git'}.intersection(rel.parts) and path.suffix not in ('.pyc','.log','.sqlite3'):
                assert rel.as_posix()=='runtime/python/Lib/site-packages/docx/templates/default.docx' or path.suffix.lower() not in ('.gguf','.onnx','.docx','.doc','.pdf','.xls','.xlsx')
                z.write(path,path.relative_to(root.parent))
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        print(len(z.namelist()),target.stat().st_size,hashlib.file_digest(target.open('rb'),'sha256').hexdigest())

