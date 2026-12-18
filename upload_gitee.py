"""Upload only verified release assets to the publisher's Gitee release."""
import subprocess
import requests
from create_gitee_repo import api,cli,endpoint,owner


def upload(tag,out,names,notes=None):
    if api('api','/user').get('login') != owner:
        raise SystemExit('请先使用正确的 Gitee 账号登录')
    releases=api('api',endpoint+'/releases?direction=desc')
    release=next((r for r in releases if r['tag_name']==tag),None)
    if not release and notes and isinstance(releases,list):
        subprocess.run([str(cli),'--no-tui','release','create','-R',endpoint.split('/repos/')[1],'--tag',tag,'--target','master','-n','知序刷题 '+tag[1:],'-b',notes],check=True,timeout=90)
        release=next((r for r in api('api',endpoint+'/releases?direction=desc') if r['tag_name']==tag),None)
    if not release:raise SystemExit('尚未创建对应标签的发行版')
    route=endpoint+'/releases/'+str(int(release['id']))+'/attach_files'
    existing=api('api',route)
    if not isinstance(existing,list):raise SystemExit('无法读取现有附件')
    with requests.Session() as session:
        session.trust_env=False
        for name in names:
            path=out/name
            if any(name in (a.get('name'),a.get('file_name')) for a in existing):
                print('已存在',name,flush=True)
                continue
            print('上传',name,path.stat().st_size,flush=True)
            with path.open('rb') as f:
                auth=subprocess.check_output([str(cli),'auth','token','--hostname','gitee.com'],stderr=subprocess.DEVNULL,timeout=12).strip()
                response=session.post('https://gitee.com/api/v5'+route,data={'access_token':auth},
                    files={'file':(name,f,'application/json' if name.endswith('.json') else 'application/octet-stream' if name.endswith('.exe') else 'application/zip')},
                    timeout=(360,360),allow_redirects=False)
            print('HTTP',response.status_code,flush=True)
            if response.status_code not in (200,201):
                if any(word in response.text.lower() for word in ('配额','容量','空间不足','quota','1 gb','1gb','总大小')):
                    raise SystemExit('Gitee 提示附件容量不足，请核对仓库配额')
                raise SystemExit('上传未完成')
            if not response.json().get('id'):raise SystemExit('未确认附件编号')
    print('完成',len(api('api',route)),'个附件')

if __name__=='__main__':
    from publish_gitee import out,tag
    from publish_github import release_notes
    upload(tag,out,['Zhixu-Setup.exe','zhixu-patch.zip','zhixu-windows-x64.zip','update.json'],'[点击下载 Windows 安装向导](https://gitee.com/szg66666/zhixu-releases/releases/download/'+tag+'/Zhixu-Setup.exe)\n\n'+release_notes(out))
