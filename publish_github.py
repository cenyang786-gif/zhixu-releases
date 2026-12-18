"""Publish a verified local build to the dedicated GitHub distribution repository."""
from pathlib import Path
import hashlib, json, os, shutil, subprocess, zipfile
import updates

os.chdir(updates.ROOT)
repo='cenyang786-gif/zhixu-releases'
gh=shutil.which('gh') or str(Path(os.environ['LOCALAPPDATA'])/'ZhixuPublisher/gh-2.108.0/bin/gh.exe')

def run(*args):
    return subprocess.check_output([gh,*args],encoding='utf8',timeout=600).strip()

def release_notes(folder):
    notes='首次安装请下载 Zhixu-Setup.exe。免安装版请下载 zhixu-windows-x64.zip。已有用户在「设置」中检查更新，下载后按提示重启，未显示重启按钮的旧版请退出再打开。手动升级前请备份 data 和 .env，安装时选择原程序目录。'
    notes+='\n\n- 题目列表可跨页勾选任意多道题，支持逐题检查，也可按学科、题型删除。整库删除单独放在「管理 → 危险操作」。\n- 删除题目、资料或题库后可以立即撤销，重启后仍可在「我的题库 → 回收站」恢复，保留关联作答和标记。\n- 「让 AI 帮我整理成模板」先整理全部文件，再从总览逐题核对。学科选填，缺失时可沿用同一文件已确认的学科。仅已确认的题目可导出 Excel 或导入题库，原文件保留不变。\n- 核对原文时可框选提取标准答案。文字层在本机读取，图片选区经同意后交给已连接的云端视觉模型识别。\n- 开启「打乱选项」后，返回同一道题时会重新随机排列可移动的选项，保留已选内容和判断结果。'
    for name in ['Zhixu-Setup.exe','zhixu-windows-x64.zip']:
        notes+='\n\n'+name+' SHA-256 '+hashlib.sha256((folder/name).read_bytes()).hexdigest()
    return notes

def check_installer(folder,version):
    import filecmp
    setup=folder/'Zhixu-Setup.exe'
    if not filecmp.cmp(setup,Path('dist')/f'Zhixu-Setup-{version}.exe',shallow=False):
        raise SystemExit('安装向导版本不一致')
    if (folder/'zhixu-windows-x64.zip').read_bytes() not in setup.read_bytes():
        raise SystemExit('安装向导与完整包不匹配')
    return setup

def main():
    folder=Path('dist/GitHub')
    assets=[folder/x for x in ('zhixu-windows-x64.zip','zhixu-patch.zip','update.json')]
    full,patch,manifest=assets
    cfg=updates.config()
    info=updates.verify(manifest.read_bytes(),cfg)
    files=updates.validate(info,patch.read_bytes())
    if cfg['repo']!=repo or cfg['version']!=info['version']:raise SystemExit('发布配置与签名信息不一致')
    tag='v'+info['version']
    with zipfile.ZipFile(full) as z:
        if z.testzip() or json.loads(z.read('知序刷题/update-channel.json'))!=cfg:raise SystemExit('完整包校验失败')
        for name in z.namelist():
            if name.endswith(('/.env','.dpapi','.key','.sqlite3','.log')) or '/data/' in name or (name.endswith('.pem') and not name.endswith('/certifi/cacert.pem')):
                raise SystemExit('发现非发布文件，停止发布')
        if any(z.read('知序刷题/'+n)!=data for n,data in files.items()):raise SystemExit('更新包与完整版不一致')
    print('已核对发布文件',tag,flush=True)
    if run('api','user','--jq','.login').lower()!=repo.split('/')[0]:raise SystemExit('登录账号不匹配')
    if subprocess.run([gh,'api','repos/'+repo,'--silent'],stderr=subprocess.DEVNULL).returncode:
        print(run('repo','create',repo,'--public','--add-readme','--description','知序刷题 Windows 桌面版下载和更新'),flush=True)
    details=json.loads(run('api','repos/'+repo))
    if details['full_name'].lower()!=repo or details['private'] or not details['permissions']['admin']:raise SystemExit('仓库信息不匹配')
    assets.append(check_installer(folder,info['version']))
    notes='[点击下载 Windows 安装向导](https://github.com/'+repo+'/releases/download/'+tag+'/Zhixu-Setup.exe)\n\n'+release_notes(folder)
    print(run('release','create',tag,*map(str,assets),'--repo',repo,'--title','知序刷题 '+info['version'],'--notes',notes,'--latest'),flush=True)

if __name__=='__main__':main()
