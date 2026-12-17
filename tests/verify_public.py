"""Compare public release downloads against the signed local distribution."""
from pathlib import Path
import sys,hashlib,json,requests,zipfile
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import updates
folder=root/'dist/GitHub'
target=updates.config()['version']
with zipfile.ZipFile(root/'dist/知序刷题-1.3.2-Windows-x64.zip') as z:
    cfg=json.loads(z.read('知序刷题/update-channel.json'))
def digest(path):
    with path.open('rb') as file:return hashlib.file_digest(file,'sha256').hexdigest()
def check(source):
    raw,info,base=updates.lookup(updates.GITHUB,source,cfg)
    print(source,base,info['version'],info['size'],flush=True)
    assert info['version']==target and info['runtime']==cfg['runtime'] and raw==(folder/'update.json').read_bytes()
    blob=updates.read_url(base+'zhixu-patch.zip',info['size'])
    updates.validate(info,blob)
    assert blob==(folder/'zhixu-patch.zip').read_bytes()
    print('PASS signature + patch',source,flush=True)
    if source=='Gitee':
        for name in ('Zhixu-Setup.exe','zhixu-windows-x64.zip'):
            h=hashlib.sha256()
            link='https://gitee.com/'+updates.GITEE+'/releases/download/latest/'+name if name.endswith('.exe') else base+name
            with requests.get(link,stream=True,timeout=(15,90)) as response:
                response.raise_for_status()
                for part in response.iter_content(1024*128):h.update(part)
            print(name,h.hexdigest(),flush=True)
            assert digest(folder/name)==h.hexdigest()
    else:
        import publish_github
        data=json.loads(publish_github.run('api','repos/'+updates.GITHUB+'/releases/latest'))
        assert data['tag_name']=='v'+target
        assets={item['name']:item['digest'] for item in data['assets']}
        for name in ['Zhixu-Setup.exe','zhixu-windows-x64.zip','update.json','zhixu-patch.zip']:
            assert assets[name]=='sha256:'+digest(folder/name)
    print('PASS all public assets',source)
if __name__=='__main__':check(sys.argv[1])
