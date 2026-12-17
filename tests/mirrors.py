from pathlib import Path
from unittest.mock import patch
import json,sys,zipfile
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import updates
folder=root/'dist/GitHub'
with zipfile.ZipFile(root/'dist/知序刷题-1.3.0-Windows-x64.zip') as z:
    cfg=json.loads(z.read('知序刷题/update-channel.json'))
repo=cfg['repo']
target=updates.config()['version']
def gitee(url,limit):
    if url.endswith('/latest'):return json.dumps(dict(tag_name='v'+target)).encode()
    assert '/releases/download/v'+target+'/' in url
    return (folder/url.split('/')[-1]).read_bytes()
def github(repo,asset,limit):
    return (folder/asset).read_bytes()
with patch.object(updates,'read_url',gitee),patch.object(updates,'fetch',side_effect=AssertionError()) as alt:
    src,raw,info,prefix,_=updates.get_release(repo,cfg)
    assert src=='Gitee' and info['runtime']==cfg['runtime']
    assert updates.get_release(repo,cfg,target)[0]=='Gitee' and not alt.called
for bad in ('update.json','zhixu-patch.zip','latest'):
    def broken(url,limit):
        if url.endswith(bad):return b'invalid'
        return gitee(url,limit)
    with patch.object(updates,'read_url',broken),patch.object(updates,'fetch',github):
        assert updates.get_release(repo,cfg,target)[0]=='GitHub'
with patch.object(updates,'read_url',side_effect=TimeoutError()),patch.object(updates,'fetch',side_effect=TimeoutError()):
    try:updates.get_release(repo,cfg)
    except ValueError:pass
    else:raise AssertionError()
print('PASS Gitee first, signed mirrors, GitHub fallback, bad tag/manifest/patch, both offline, 1.3.0 compatibility')
