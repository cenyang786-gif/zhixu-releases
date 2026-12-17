"""Create the public release repository through the authenticated official CLI."""
import json, os, subprocess, sys
from pathlib import Path
import requests

cli=Path(os.environ['LOCALAPPDATA'])/'ZhixuPublisher/gitee/gitee.exe'
owner='szg66666'
name='zhixu-releases'
repo=owner+'/'+name
endpoint='/repos/'+repo

def api(*args):
    result=subprocess.run([str(cli),'--no-tui',*args],capture_output=True,timeout=50)
    if result.returncode:return {}
    try:return json.loads(result.stdout)
    except ValueError:return {}

def main():
    profile=api('api','/user')
    if profile.get('login','').lower()!=owner:
        sys.exit('未确认 szg66666 登录身份，未创建仓库。')
    data=api('api',endpoint)
    if not data:
        print('创建已初始化的发布仓库',flush=True)
        api('repo','create','--name',name,'--auto-init','--description','知序刷题 Windows 桌面版下载和更新','--json')
        data=api('api',endpoint)
    if data.get('full_name','').lower()!=repo:
        sys.exit('Gitee 尚未确认创建成功，请检查账号的仓库权限。')
    if data.get('private') is True:
        print('仓库已创建，正在申请公开',flush=True)
        api('api',endpoint,'--method','PATCH','--body',json.dumps(dict(name=name,private=False)))
    resp=requests.get('https://gitee.com/api/v5'+endpoint,timeout=12)
    if resp.status_code!=200 or resp.json().get('full_name','').lower()!=repo:
        sys.exit('仓库已创建，尚未公开。请在 Gitee 的仓库管理页面申请开源。')
    print('公开访问验证通过 https://gitee.com/'+repo)

if __name__=='__main__':main()
