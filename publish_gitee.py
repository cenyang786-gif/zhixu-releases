"""Prepare verified release attachments and open Gitee's own authenticated web form."""
import os, webbrowser, shutil, zipfile, hashlib
from pathlib import Path
import requests,updates
os.chdir(updates.ROOT)
source=Path('dist/GitHub')
cfg=updates.config()
manifest=(source/'update.json').read_bytes()
info=updates.verify(manifest,cfg)
tag='v'+info['version']
files=updates.validate(info,(source/'zhixu-patch.zip').read_bytes())
full=source/'zhixu-windows-x64.zip'
with zipfile.ZipFile(full) as z:
    if z.testzip() or any(z.read('知序刷题/'+name)!=val for name,val in files.items()):
        raise SystemExit('完整包与更新包不一致，请重新打包。')
    if any('/data/' in s or s.endswith(('/.env','.sqlite3','.dpapi','.log')) for s in z.namelist()):
        raise SystemExit('包内有私人文件，已取消。')
from publish_github import check_installer
if info['version']!=cfg['version'] or cfg['repo']!=updates.GITHUB:raise SystemExit('更新版本不一致')
check_installer(source,info['version'])
out=Path('dist/Gitee')/tag
out.mkdir(exist_ok=True,parents=True)
for name in ['update.json','zhixu-patch.zip','zhixu-windows-x64.zip','Zhixu-Setup.exe']:
    shutil.copyfile(source/name,out/name)
print('已备好发行附件',tag,out)
if __name__=='__main__' and '--prepare' not in __import__('sys').argv:
    url='https://gitee.com/'+updates.GITEE
    try:
        r=requests.get('https://gitee.com/api/v5/repos/'+updates.GITEE,timeout=10)
        if r.status_code==404:
            print('请使用 szg66666 新建 zhixu-releases 仓库，初始化 README，设为公开后再运行本工具。')
            webbrowser.open('https://gitee.com/projects/new')
            raise SystemExit()
        r.raise_for_status()
        if r.json()['full_name'].lower()!=updates.GITEE:raise SystemExit('请核对仓库地址。')
    except requests.RequestException:
        raise SystemExit('网络异常，暂时无法确认仓库状态。')
    print('请新建标签 '+tag+'，标题填写 知序刷题 '+info['version']+'，将文件夹中的四个文件一起拖入附件栏并发布。')
    print('版本说明可填写：首次安装下载 Zhixu-Setup.exe，老用户请在设置中检查更新。')
    os.startfile(out.resolve())
    webbrowser.open(url+'/releases/new')
    input('发布后按回车，验证国内下载线路。')
    try:
        _,online,base=updates.lookup(updates.GITHUB,'Gitee',cfg)
        if online!=info:raise ValueError()
        updates.validate(info,updates.read_url(base+'zhixu-patch.zip',info['size']))
        print('已通过公开下载和签名验证。下载地址：'+base+full.name)
    except Exception:
        print('未找到匹配的公开版本，请确认标签、附件和仓库公开状态。')
