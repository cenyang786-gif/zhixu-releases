"""Build the interactive installer from the exact, clean portable release."""
from pathlib import Path
import hashlib,sys,json,zipfile,subprocess,os,tempfile
import updates
root=Path(__file__).resolve().parent
def build(version):
    updates.version(version)
    os.chdir(root)
    zpath=root/'dist'/f'知序刷题-{version}-Windows-x64.zip'
    output=root/'dist'/f'Zhixu-Setup-{version}.exe'
    sha=hashlib.sha256(zpath.read_bytes()).hexdigest().upper()
    with zipfile.ZipFile(zpath) as z:
        assert z.testzip() is None
        assert json.loads(z.read('知序刷题/update-channel.json'))['version']==version
        files=[]
        for item in z.namelist():
            prefix,relative=item.split('/',1)
            if prefix!='知序刷题' or not relative or any(part.lower() in ('..','data','.env','.git') for part in relative.split('/')) or relative.lower().endswith(('.db','.sqlite3','.log','.dpapi','.key')):
                raise ValueError('Unexpected file '+item)
            files.append(relative.replace('/','\\'))
    with tempfile.TemporaryDirectory(dir='dist') as temp:
        tmp=Path(temp)
        manifest=tmp/'files.txt'
        manifest.write_text('\n'.join(files),encoding='utf8')
        info=tmp/'version.cs'
        info.write_text('using System.Reflection;\n[assembly: AssemblyVersion("'+version+'.0")]\n[assembly: AssemblyProduct("知序刷题")]\nstatic class Build { public const string Hash="'+sha+'"; }',encoding='utf-8-sig')
        args=[str(Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'),'/nologo','/target:winexe','/platform:x64','/codepage:65001','/optimize+',r'/win32icon:desktop\app.ico']
        common=[r'desktop\InstallCommon.cs',str(info)]
        un=tmp/'remove.exe'
        subprocess.run(args+['/out:'+str(un),'/resource:'+str(manifest)+',files',r'desktop\Uninstall.cs']+common,check=True)
        subprocess.run(args+['/out:'+str(output),'/reference:System.IO.Compression.dll','/resource:'+str(zpath)+',payload','/resource:'+str(un)+',remove',r'desktop\Setup.cs']+common,check=True)
    print(output,output.stat().st_size,hashlib.sha256(output.read_bytes()).hexdigest())
    return output

if __name__=='__main__':build(sys.argv[1] if len(sys.argv)>1 else updates.config()['version'])
