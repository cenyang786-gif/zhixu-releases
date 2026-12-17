"""Exercise a real restart using only a temporary copy of the desktop."""
import hashlib,http.client,json,mmap,os,shutil,subprocess,tempfile,time,zipfile
from pathlib import Path
import win32api,win32con,win32gui,win32process

root=Path(__file__).resolve().parents[1]
def wait_for(fn,timeout=50):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        value=fn()
        if value:return value
        time.sleep(.25)
    raise AssertionError('timeout: '+fn.__name__)

with tempfile.TemporaryDirectory() as folder:
    with zipfile.ZipFile(root/'dist/知序刷题-1.3.12-Windows-x64.zip') as z:z.extractall(folder)
    place=Path(folder)/'知序刷题'
    exe=place/'知序刷题.exe'
    # Bootstrap only the restart handler to exercise compatibility with an old launcher.
    for name in ('updates.py','app.py','static/app.js'):shutil.copyfile(root/name,place/name)
    name='Local\\Zhixu-Service-'+hashlib.sha256(str(place).lower().encode()).hexdigest()[:20]+'-Port'
    def get_port():
        with mmap.mmap(-1,2,tagname=name) as shared:return int.from_bytes(shared[:],'little')
    def update(action):
        conn=http.client.HTTPConnection('127.0.0.1',get_port(),timeout=12)
        try:
            conn.request('POST','/api/update',json.dumps(dict(action=action)),{'Content-Type':'application/json','X-Study':'1'})
            r=conn.getresponse()
            return r.status,json.loads(r.read())
        finally:conn.close()
    def find_test_window():
        matches=[]
        def accept(hwnd,_):
            if win32gui.GetWindowText(hwnd)=='知序刷题':
                pid=win32process.GetWindowThreadProcessId(hwnd)[1]
                handle=win32api.OpenProcess(0x1000,False,pid)
                if exe.samefile(win32process.GetModuleFileNameEx(handle,0)):matches.append((hwnd,pid))
            return True
        win32gui.EnumWindows(accept,None)
        return matches[0] if matches else None
    env={k:v for k,v in os.environ.items() if not k.startswith(('STUDY_','PYTHON')) and k not in ('AI_KEY','DEEPSEEK_API_KEY')}
    env.update(PYTHON_DOTENV_DISABLED='1',PORT='0')
    si=subprocess.STARTUPINFO()
    si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow=win32con.SW_SHOWMINNOACTIVE
    host=subprocess.Popen([str(exe)],cwd=place,env=env,startupinfo=si)
    try:
        first=wait_for(get_port)
        time.sleep(2)
        code,state=update('state')
        assert code==200 and state['desktop'] and not state['pending'],state
        assert update('restart')[0]==400
        pending=place/'.zhixu-pending'
        pending.mkdir()
        out=root/'dist/GitHub'
        shutil.copyfile(out/'update.json',pending/'manifest')
        (pending/'patch').write_bytes(b'corrupted')
        assert update('restart')[0]==400 and host.poll() is None
        shutil.copyfile(out/'zhixu-patch.zip',pending/'patch')
        print('Verified refusal before download and on corrupt patch',flush=True)
        code,state=update('restart')
        assert code==200 and state['restarting'],(code,state)
        host.wait(timeout=20)
        wait_for(get_port)
        hwnd,pid=wait_for(find_test_window)
        assert pid!=host.pid
        time.sleep(2)
        code,state=update('state')
        assert not state['pending'] and state['version']==json.loads((root/'update-channel.json').read_text())['version'],state
        assert (place/'data/backups'/('before-'+state['version']+'.sqlite3')).exists()
        print('PASS real restart, signed update, backup and one new desktop',state['version'])
    finally:
        test_window=find_test_window()
        if test_window:
            win32gui.PostMessage(test_window[0],win32con.WM_CLOSE,0,0)
            wait_for(lambda:not find_test_window(),20)
        time.sleep(2)
