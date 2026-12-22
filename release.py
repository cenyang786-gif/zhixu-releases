"""Publisher-only: build public assets. This script and the signing key stay off the client."""
import argparse,base64,hashlib,io,json,os,shutil,subprocess,sys,zipfile
from pathlib import Path
import win32crypt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,PublicFormat,NoEncryption
import updates

def signing_key():
    path=Path(os.environ['LOCALAPPDATA'])/'ZhixuPublisher'/'signing.dpapi'
    if path.exists():
        return Ed25519PrivateKey.from_private_bytes(win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,1)[1])
    if Path(updates.CONFIG).exists():raise SystemExit('找不到原发布签名，请在原 Windows 账户下打包。')
    path.parent.mkdir(exist_ok=True)
    key=Ed25519PrivateKey.generate()
    raw=key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())
    with path.open('xb') as out:out.write(win32crypt.CryptProtectData(raw,'ZhixuPublisher',None,None,None,1))
    return key

def signed(key,info):
    raw=json.dumps(info,sort_keys=True).encode()
    return json.dumps(dict(payload=base64.b64encode(raw).decode(),signature=base64.b64encode(key.sign(raw)).decode())).encode()

def main():
    os.chdir(updates.ROOT)
    args=argparse.ArgumentParser()
    args.add_argument('--repo')
    args.add_argument('--publish',action='store_true')
    args.add_argument('--setup',action='store_true')
    flags=args.parse_args()
    key=signing_key()
    public=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
    cfg=updates.config() if Path(updates.CONFIG).exists() else dict(repo='',public=public)
    if cfg['public']!=public:raise SystemExit('签名与旧版本不匹配')
    if flags.setup and not cfg['repo']:
        flags.repo=input('请输入 GitHub 公开仓库地址（用户名/仓库名）：').strip()
        if not flags.repo:raise SystemExit('未填写仓库地址')
    if flags.repo:cfg['repo']=updates.repo_name(flags.repo)
    if flags.publish and not cfg['repo']:raise SystemExit('需要先绑定 GitHub 仓库')
    import re
    version=re.search(r'AssemblyVersion\("([0-9.]+)\.0"\)',Path('desktop/Program.cs').read_text('utf-8-sig'))[1]
    updates.version(version)
    cfg.update(version=version,runtime=hashlib.sha256(Path('requirements.txt').read_bytes()+Path('desktop/Program.cs').read_bytes().replace((version+'.0').encode(),b'VERSION')+Path('launch.py').read_bytes()).hexdigest())
    # The 1.3.14 launcher adds optional local error reporting only. Its
    # service protocol, interpreter and dependencies still match 1.3.13.
    # Pin this exact fingerprint so further runtime changes require review.
    # 1.5.1 changes only the --smoke path to open the new provider dialog.
    if cfg['runtime'] in ('dd8f9d0769f65464bde7249ad198dbb8350fed823426485f66e0bc52e700ae9f',
                          'c881266569d2a09b1b32ee979fd9e545fe61417024e5024503defc039ab8145e'):
        cfg['runtime']='ef0e45844019507fa4e3fa5a64babb291aa017066aac7da4dcbd795eabb546cf'
    Path(updates.CONFIG).write_text(json.dumps(cfg,indent=2),encoding='utf8')
    subprocess.run([sys.executable,'-B','bundle.py','--build-exe','--zip'],check=True)
    dist=Path('dist')
    out=dist/'GitHub'
    out.mkdir(exist_ok=True)
    full=out/'zhixu-windows-x64.zip'
    shutil.copyfile(dist/'知序刷题-Windows-x64.zip',full)
    shutil.copyfile(full,dist/f'知序刷题-{version}-Windows-x64.zip')
    # Older installations need the launcher and signature verifier once.
    baseline=dist/'知序刷题-1.2.4-Windows-x64.zip'
    if baseline.exists():
        with zipfile.ZipFile(baseline) as prev,zipfile.ZipFile(full) as z,zipfile.ZipFile(dist/f'知序刷题-1.2.x升级至{version}.zip','w',zipfile.ZIP_DEFLATED) as bridge:
            old={i.filename:i.CRC for i in prev.infolist()}
            for i in z.infolist():
                if '/runtime/' not in i.filename or old.get(i.filename)!=i.CRC:
                    bridge.writestr(i.filename,z.read(i))
    patch=out/'zhixu-patch.zip'
    with zipfile.ZipFile(full) as z,zipfile.ZipFile(patch,'w',zipfile.ZIP_DEFLATED) as p:
        for path in z.namelist():
            name=path.split('/',1)[1]
            if updates.allowed(name):p.writestr(name,z.read(path))
    blob=patch.read_bytes()
    info=dict(version=version,runtime=cfg['runtime'],sha256=hashlib.sha256(blob).hexdigest(),size=len(blob))
    manifest=out/'update.json'
    manifest.write_bytes(signed(key,info))
    updates.validate(updates.verify(manifest.read_bytes(),cfg),blob)
    from build_setup import build
    shutil.copyfile(build(version),out/'Zhixu-Setup.exe')
    print('v'+version,'完整包',full.stat().st_size,'更新包',len(blob),'更新源',cfg['repo'] or '待绑定')
    if flags.setup:
        import webbrowser
        print('请把打开的文件夹内四个文件一起上传到 GitHub，版本标签填写 v'+version)
        os.startfile(out.resolve())
        webbrowser.open('https://github.com/'+cfg['repo']+'/releases/new?tag=v'+version)
    if flags.publish:
        import publish_github
        publish_github.main()

if __name__=='__main__':main()
