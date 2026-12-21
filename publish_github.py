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
    notes+='\n\n- 支持为不同 AI 供应商单独设置连接超时（默认 10 秒）和读取超时（默认 90 秒）。感谢 Carrance-Carro 提交 Gitee 合并请求 !2。\n- 下载中、自动重启倒计时内或选择稍后重启后，可取消更新。进入重启安装后无法取消。\n- 从我的题库、全部题目、错题本、易错题、收藏夹、不会的题、已掌握和学习记录进入背题模式。列表按筛选跨页汇总，支持回顾单轮练习或已交卷考试。\n- 在「连接 AI」添加多套供应商接口，在助手下拉菜单切换供应商和模型。默认导入与批改连接保持独立。\n- AI 助手的模型、推理强度和功能菜单在对话框内就近展开，按 Esc 收起。\n- 点击助手输入框下方的模型名，搜索当前接口的模型或手动输入 ID。切换仅影响本窗口的 AI 助手与解题，不影响导入、批改。\n- 可调节支持模型的推理强度，点击调节图标查看功能。支持的接口可为下一次提问开启联网搜索并查看来源。搜索会发送相关内容，可能产生额外费用。\n- 同版本更新：已装早期 1.5.0 的用户请备份 data 和 .env，退出后用本次安装向导覆盖安装到原目录。'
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
