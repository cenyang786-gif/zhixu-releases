"""Test both launch paths with the real Windows zip and a temporary empty library."""
import hashlib
import http.client
import os
import queue
import socket
import subprocess
import tempfile
import threading
import zipfile
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
HOST = '127.0.0.1'
OLD_RANGE = range(8765, 8796)
ENV = {k: v for k,v in os.environ.items()
       if not k.startswith(('STUDY_', 'PYTHON')) and k not in ('PORT','AI_KEY','DEEPSEEK_API_KEY')}
ENV.update(PYTHONUTF8='1', PYTHON_DOTENV_DISABLED='1')
# Replace only the browser UI. Let the test stop its private service over stdin.
BROWSER_TEST = """
import os, runpy, webbrowser
def opened(url):
    os.environ['STUDY_WINDOW']='1'
    print('TEST_URL '+url,flush=True)
webbrowser.open=opened
runpy.run_path('launch.py',run_name='__main__')
"""


def desktop_smoke(place):
    report = place / 'desktop-test.log'
    report.write_text('')
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    subprocess.run([str(place/'知序刷题.exe'),'--smoke'], cwd=place, env=ENV,
                   startupinfo=si, timeout=60, check=True)
    result = report.read_text(encoding='utf-8-sig')
    print(result, flush=True)
    assert result.startswith('PASS | ') and 'questions\\":0' in result and 'files\\":0' in result
    return result.split(' | ')[1]


def browser(place, env=ENV):
    cmd = [str(place/'runtime/python/python.exe'),'-s','-B','-u','-c',BROWSER_TEST]
    proc = subprocess.Popen(cmd, cwd=place, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf8')
    urls = queue.Queue()
    def read():
        for line in proc.stdout:
            if line.startswith('TEST_URL '):
                urls.put(line.split()[1])
        urls.put(None)
    threading.Thread(target=read,daemon=True).start()
    try:
        url = urls.get(timeout=25)
        assert url, 'Missing browser URL'
        return proc, url
    except BaseException:
        proc.stdin.close()
        proc.wait(timeout=15)
        raise


def check_url(place, url):
    address = urlsplit(url)
    assert address.hostname == HOST and address.port not in OLD_RANGE, url
    expected = hashlib.sha256(str(place.resolve()).lower().encode()).hexdigest()[:20].encode()
    conn = http.client.HTTPConnection(HOST, address.port, timeout=5)
    try:
        conn.request('GET','/instance')
        assert conn.getresponse().read() == expected
        conn.request('GET','/')
        assert '知序 · 智能刷题' in conn.getresponse().read().decode()
    finally:
        conn.close()


with tempfile.TemporaryDirectory(prefix='zhixu-ports-') as temp, ExitStack() as stack:
    place = Path(temp)/'知序刷题'
    with zipfile.ZipFile(ROOT/'dist/知序刷题-Windows-x64.zip') as archive:
        assert archive.testzip() is None
        assert not any('/data/' in n or n.endswith(('/.env','.log','.sqlite3')) for n in archive.namelist())
        archive.extractall(temp)
    occupied = 0
    for port in OLD_RANGE:
        sock = stack.enter_context(socket.socket())
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            if exc.winerror not in (10013,10048):
                raise
        else:
            sock.listen()
            occupied += 1
    print('Old ports blocked:', occupied, 'already unavailable:', len(OLD_RANGE)-occupied, flush=True)
    assert urlsplit(desktop_smoke(place)).port not in OLD_RANGE
    owner, url = browser(place)
    try:
        check_url(place, url)
        print('Browser fallback',url,flush=True)
        again, repeated = browser(place)
        assert again.wait(timeout=8) == 0 and repeated == url
        assert desktop_smoke(place) == url
        check_url(place, url)
        print('Same-folder repeated launch reused the service.',flush=True)
    finally:
        owner.stdin.close()
        assert owner.wait(timeout=20) == 0
    with socket.socket() as sock:
        sock.bind((HOST,0))
        free = sock.getsockname()[1]
    other, chosen = browser(place, dict(ENV,PORT=str(free)))
    try:
        check_url(place,chosen)
        assert urlsplit(chosen).port == free
        print('Preferred port used when free:', free)
    finally:
        other.stdin.close()
        assert other.wait(timeout=20) == 0
print('PASS: occupied range, desktop, browser, reuse, preferred port and clean archive.')
