"""Signed, local-only staging of application updates. No credentials needed for downloads."""
import base64, hashlib, io, json, os, re, shutil, tempfile, threading, zipfile
import logging
from collections import deque
import diagnostics
from pathlib import Path

ROOT=Path(__file__).resolve().parent
LOCK=threading.Lock()
# Readers must not wait behind the download lock. Only the thread holding
# LOCK writes snapshots, and no file contents or URLs are exposed to the UI.
_progress_lock=threading.Lock()
_progress=dict(phase='idle')

# Cancellation must be acknowledged even while the network reader holds LOCK.
# A short queue also covers a cancel request arriving before its download.
_transfer_lock=threading.Lock()
_cancelled=deque(maxlen=32)
_current=None
_staged=None
_stop=threading.Event()

class DownloadCancelled(Exception):pass

def check_cancelled():
    if _stop.is_set():raise DownloadCancelled()

def cancel_update(token):
    with _transfer_lock:
        if token and token not in _cancelled:_cancelled.append(token)
        if _current is not None and (not token or token==_current):
            _stop.set()
            return dict(cancelled=True)
        if token and token!=_staged:return dict(cancelled=True)
    with LOCK:
        if _restarting:raise ValueError('已开始重启，无法取消更新。')
        if token and token!=_staged:return dict(cancelled=True)
        pending=ROOT/PENDING
        if pending.is_dir():
            # Only detach our own two files. Never recursively remove user content.
            if pending.is_symlink() or pending.resolve()!=ROOT.resolve()/PENDING or any(
                    p.name not in ('manifest','patch') or not p.is_file() for p in pending.iterdir()):
                raise ValueError('更新目录异常，未移除文件。')
            with tempfile.TemporaryDirectory(dir=ROOT) as temp:
                pending.rename(Path(temp)/'cancelled')
        _publish('cancelled')
        return dict(cancelled=True)

def download_progress():
    with _progress_lock:return dict(_progress)

def _publish(phase,**fields):
    with _progress_lock:
        if phase=='connecting':_progress.clear()
        _progress.update(phase=phase,**fields)

CONFIG='update-channel.json'
PENDING='.zhixu-pending'
GITEE='szg66666/zhixu-releases'
GITHUB='cenyang786-gif/zhixu-releases'
LIMIT=12*1024*1024
FILES=set('app.py engine.py grade.py documents.py extract.py knowledge.py office.py storage.py subjects.py word_import.py updates.py 使用说明.txt'.split())

def config():
    return json.loads((ROOT/CONFIG).read_text('utf-8-sig'))

def version(s):
    if not isinstance(s,str) or not re.fullmatch(r'(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}',s):
        raise ValueError('版本号无效')
    return tuple(map(int,s.split('.')))

def repo_name(s):
    s=s.strip().removeprefix('https://github.com/').rstrip('/').removesuffix('.git')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9._-]{0,99}',s):
        raise ValueError('请填写 GitHub 仓库地址，例如 用户名/仓库名')
    return s

def allowed(name):
    return name in FILES or bool(re.fullmatch(r'static/[A-Za-z0-9_-]+\.(?:js|css|html|svg|txt)',name))

def fetch(repo,asset,limit):
    return read_url('https://github.com/'+repo_name(repo)+'/releases/latest/download/'+asset,limit)

def read_url(url,limit):
    import requests
    check_cancelled()
    with requests.Session() as client:
        client.trust_env=False
        with client.get(url,stream=True,timeout=(6,20)) as response:
            if not response.url.startswith('https://'):raise ValueError('下载地址必须使用 HTTPS')
            if response.status_code==404:raise ValueError('未找到更新文件，请检查仓库地址及最新公开版本。')
            response.raise_for_status()
            buf=bytearray()
            patch=url.endswith('/zhixu-patch.zip')
            for part in response.iter_content(16384 if patch else 65536):
                check_cancelled()
                buf.extend(part)
                if len(buf)>limit:raise ValueError('更新文件超出大小限制')
                if patch:_publish('downloading',received=len(buf),total=limit)
            return bytes(buf)

def verify(raw,cfg):
    from ecdsa import VerifyingKey,Ed25519
    try:
        envelope=json.loads(raw)
        payload=base64.b64decode(envelope['payload'],validate=True)
        key=VerifyingKey.from_string(bytes.fromhex(cfg['public']),curve=Ed25519)
        key.verify(base64.b64decode(envelope['signature'],validate=True),payload)
        info=json.loads(payload)
        version(info['version'])
        if not 0<info['size']<=LIMIT or not re.fullmatch('[a-f0-9]{64}',info['sha256']):raise ValueError()
        return info
    except Exception as exc:raise ValueError('更新签名或版本信息不正确，已拒绝安装。') from exc

def validate(info,blob):
    if len(blob)!=info['size'] or hashlib.sha256(blob).hexdigest()!=info['sha256']:
        raise ValueError('下载不完整或校验失败，请重试。')
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=z.namelist()
        if (len(set(names))!=len(names) or not all(map(allowed,names)) or
            not {'app.py','static/app.js','static/index.html'}<=set(names) or sum(x.file_size for x in z.infolist())>LIMIT*3):
            raise ValueError('更新包目录不正确。')
        return {n:z.read(n) for n in names}

def sources(repo):
    if repo==GITHUB:yield 'Gitee'
    yield 'GitHub'

def lookup(repo,source,cfg):
    if source=='Gitee':
        import requests
        try:release=json.loads(read_url('https://gitee.com/api/v5/repos/'+GITEE+'/releases/latest',262144))
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code not in (403,429):raise
            prefix='https://gitee.com/'+GITEE+'/releases/download/latest/'
            raw=read_url(prefix+'update.json',16384)
            return raw,verify(raw,cfg),prefix
        tag=release['tag_name']
        version(tag.removeprefix('v'))
        prefix='https://gitee.com/'+GITEE+'/releases/download/'+tag+'/'
        raw=read_url(prefix+'update.json',16384)
        info=verify(raw,cfg)
        if tag.removeprefix('v')!=info['version']:raise ValueError('版本与签名不一致')
    else:
        prefix='https://github.com/'+repo+'/releases/latest/download/'
        raw=fetch(repo,'update.json',16384)
        info=verify(raw,cfg)
    return raw,info,prefix

def get_release(repo,cfg,wanted=None):
    verified=None
    for source in sources(repo):
        check_cancelled()
        if wanted:_publish('connecting',version=wanted,source=source,received=0)
        try:
            raw,info,prefix=lookup(repo,source,cfg)
            if wanted is None:
                result=(source,raw,info,prefix,None)
                if version(info['version'])>version(cfg['version']):return result
                if not verified or version(info['version'])>version(verified[2]['version']):verified=result
                continue
            if info['version']!=wanted or info['runtime']!=cfg['runtime'] or version(wanted)<=version(cfg['version']):continue
            asset='zhixu-patch.zip'
            _publish('downloading',received=0,total=info['size'])
            blob=read_url(prefix+asset,info['size']) if source=='Gitee' else fetch(repo,asset,info['size'])
            _publish('verifying',received=len(blob))
            validate(info,blob)
            return source,raw,info,prefix,blob
        except DownloadCancelled:raise
        except Exception:
            check_cancelled()
            # Never reuse a failed mirror's manifest with a different mirror's patch.
            continue
    if verified:return verified
    raise ValueError('未能取得有效的签名更新，请检查网络或稍后重新检查版本。')

def state():
    cfg=config()
    return dict(desktop=desktop_mode(),version=cfg['version'],repo=cfg['repo'],gitee=GITEE if cfg['repo']==GITHUB else '',pending=(ROOT/PENDING).is_dir(),
                message=globals().get('notice',''))

def request_update(data):
    global _current,_staged
    action=data.get('action')
    token=data.get('transfer','')
    if not isinstance(token,str) or len(token)>64:raise ValueError('更新任务无效')
    if action=='cancel':return cancel_update(token)
    if action=='progress':return download_progress()
    with LOCK:
        if action=='state':return state()
        if action=='restart':return restart_desktop()
        cfg=config()
        if (ROOT/PENDING).exists():return state()
        if action not in ('check','download'):raise ValueError('未知更新操作')
        repo=repo_name(cfg['repo'] or data.get('repo',''))
        try:
            wanted=data['version'] if action=='download' else None
            if action=='download':
                version(wanted)
                with _transfer_lock:
                    if token and token in _cancelled:raise DownloadCancelled()
                    _current=token
                check_cancelled()
            source,raw,info,prefix,blob=get_release(repo,cfg,wanted)
            check_cancelled()
            if not cfg['repo']:
                cfg['repo']=repo
                tmp=ROOT/(CONFIG+'.tmp')
                tmp.write_text(json.dumps(cfg),encoding='utf8')
                tmp.replace(ROOT/CONFIG)
            newer=version(info['version'])>version(cfg['version'])
            full=info['runtime']!=cfg['runtime']
            if action=='check':
                return dict(**state(),newer=newer,latest=info['version'],size=info['size'],full=full,source=source,fullUrl=prefix+'zhixu-windows-x64.zip')
            if not newer or full or info['version']!=data.get('version'):raise ValueError('可用版本已变化，请重新检查更新。')
            _publish('staging')
            with tempfile.TemporaryDirectory(dir=ROOT) as temp:
                folder=Path(temp)/'pending'
                folder.mkdir()
                (folder/'manifest').write_bytes(raw)
                (folder/'patch').write_bytes(blob)
                with _transfer_lock:
                    check_cancelled()
                    folder.rename(ROOT/PENDING)
                    _staged=token
                    _current=None
            _publish('ready')
            return dict(**state(),source=source,latest=info['version'],size=info['size'])
        except DownloadCancelled:
            _publish('cancelled')
            return dict(cancelled=True)
        except ValueError:
            if action=='download':_publish('failed')
            raise
        except Exception as exc:
            if action=='download':_publish('failed')
            if diagnostics.permission_error(exc):raise
            raise ValueError('无法获取更新，请检查网络连接和软件目录写入权限。') from exc
        finally:
            if action=='download':
                with _transfer_lock:
                    _current=None
                    _stop.clear()

def apply_pending():
    """Called under the startup mutex, before importing the application."""
    global notice
    pending=ROOT/PENDING
    if not pending.is_dir():return
    try:
        cfg=config()
        info,files=checked_patch(cfg)
        cfg['version']=info['version']
        files[CONFIG]=json.dumps(cfg).encode()
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            stage=Path(temp)
            for name,content in files.items():
                if name.endswith('.py'):compile(content,name,'exec')
                path=stage/'new'/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(content)
            replaced=[]
            try:
                for name in files:
                    dest=ROOT/name
                    backup=stage/'old'/name
                    if dest.exists():
                        backup.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(dest,backup)
                    (stage/'new'/name).replace(dest)
                    replaced.append((dest,backup))
            except Exception:
                for dest,backup in reversed(replaced):
                    if backup.exists():backup.replace(dest)
                    else:dest.unlink(missing_ok=True)
                raise
        notice='已更新至 '+info['version']
    except Exception as exc:
        diagnostics.record(logging.WARNING,'pending update failed',exc)
        if diagnostics.permission_error(exc):raise
        notice='更新未完成，请重新检查更新。'
    finally:
        for name in ('manifest','patch'):(pending/name).unlink(missing_ok=True)
        pending.rmdir()

def desktop_mode():
    return os.name=='nt' and os.environ.get('STUDY_WINDOW')=='1' and (ROOT/'知序刷题.exe').is_file()

def checked_patch(cfg):
    pending=ROOT/PENDING
    if not pending.is_dir():raise ValueError('请先下载更新。')
    info=verify((pending/'manifest').read_bytes(),cfg)
    if info['runtime']!=cfg['runtime'] or version(info['version'])<=version(cfg['version']):
        raise ValueError('更新版本不适用')
    return info,validate(info,(pending/'patch').read_bytes())

_restarting=False

def restart_desktop():
    """Support installed launchers which predate the restart button."""
    global _restarting
    import subprocess,sys
    if not desktop_mode():raise ValueError('请退出服务后重新打开桌面版。')
    if _restarting:raise ValueError('正在重启，请稍候。')
    checked_patch(config())
    try:
        import win32gui,win32process,win32con,win32event
        parent=os.getppid()
        windows=[]
        def collect(hwnd,_):
            if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1]==parent and win32gui.GetWindowText(hwnd)=='知序刷题':
                windows.append(hwnd)
            return True
        win32gui.EnumWindows(collect,None)
        if len(windows)!=1:raise ValueError('无法确认知序主窗口，请手动重启。')
        # A helper holds handles to both original processes before close is posted.
        # No process is terminated and the helper has no user-provided executable.
        import uuid
        name='Local\\Zhixu-Restart-'+uuid.uuid4().hex
        ready=win32event.CreateEvent(None,True,False,name)
        proc=subprocess.Popen([sys.executable,'-s','-B',str(ROOT/'updates.py'),'--reopen',str(parent),name],
            cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if win32event.WaitForSingleObject(ready,5000)!=win32event.WAIT_OBJECT_0:
            raise ValueError('未能准备自动重启，请手动关闭再打开。')
        _restarting=True
        win32gui.PostMessage(windows[0],win32con.WM_CLOSE,0,0)
        return dict(restarting=True)
    except ValueError:raise
    except Exception as e:
        _restarting=False
        raise ValueError('自动重启未完成，请手动关闭再打开。') from e

def wait_and_reopen(parent,name):
    import subprocess,win32api,win32con,win32event,win32process
    if not desktop_mode() or not re.fullmatch(r'Local\\Zhixu-Restart-[0-9a-f]{32}',name):return
    host=win32api.OpenProcess(win32con.SYNCHRONIZE|0x1000,False,parent)
    worker=win32api.OpenProcess(win32con.SYNCHRONIZE,False,os.getppid())
    exe=ROOT/'知序刷题.exe'
    if not exe.samefile(win32process.GetModuleFileNameEx(host,0)):return
    ready=win32event.OpenEvent(2,False,name)
    win32event.SetEvent(ready)
    if win32event.WaitForMultipleObjects([host,worker],True,60000)!=win32event.WAIT_OBJECT_0:return
    subprocess.Popen([str(exe)],cwd=ROOT)

if __name__=='__main__':
    import sys
    if len(sys.argv)==4 and sys.argv[1]=='--reopen':wait_and_reopen(int(sys.argv[2]),sys.argv[3])
