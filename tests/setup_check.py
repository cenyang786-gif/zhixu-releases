from pathlib import Path
import subprocess,tempfile,os,sys
root=Path(__file__).resolve().parents[1]
os.chdir(root)
with tempfile.TemporaryDirectory(dir='tests') as tmp:
    exe=Path(tmp)/'test.exe'
    subprocess.run([os.path.join(os.environ['WINDIR'],r'Microsoft.NET\Framework64\v4.0.30319\csc.exe'),'/nologo',r'/win32icon:desktop\app.ico','/platform:x64','/codepage:65001','/out:'+str(exe),str(root/'tests'/'InstallerTest.cs')],check=True)
    subprocess.run([exe,root/'dist'/('Zhixu-Setup-'+sys.argv[1]+'.exe'),tmp],check=True,timeout=160)
