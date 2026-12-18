"""Shared entry point for the Windows desktop and browser launchers."""
import hashlib
import http.client
import logging
import mmap
import os
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
IDENT = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:20]
NAME = 'Local\\Zhixu-Service-' + IDENT


@contextmanager
def startup_lock():
    import win32event
    mutex = win32event.CreateMutex(None, False, NAME)
    try:
        result = win32event.WaitForSingleObject(mutex, 30000)
        if result not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
            raise TimeoutError('另一个知序窗口还在启动，请稍后重试。')
        try:
            yield
        finally:
            win32event.ReleaseMutex(mutex)
    finally:
        mutex.Close()


def same_installation(port):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        connection.request('GET', '/instance')
        response = connection.getresponse()
        return response.status == 200 and response.read(21) == IDENT.encode()
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def main():
    os.chdir(ROOT)
    os.environ['PYTHONNOUSERSITE'] = '1'
    desktop = os.getenv('STUDY_WINDOW') == '1'
    if not desktop:
        print('知序 · 智能刷题\n正在启动，请稍候…', flush=True)
    # This two-byte Windows mapping disappears when the last launcher exits.
    # Only the server owner keeps it open. A second launch needs no port scan.
    server = None
    with mmap.mmap(-1, 2, tagname=NAME + '-Port') as shared:
        with startup_lock():
            port = int.from_bytes(shared[:], 'little')
            if port:
                if not same_installation(port):
                    raise RuntimeError('知序服务暂时没有响应，请稍后重试。')
            else:
                import updates
                updates.apply_pending()
                from app import open_server, run_server
                server = open_server()
                port = int(server.effective_port)
                shared[:] = port.to_bytes(2, 'little')
        if desktop:
            print(f'ZHIXU_PORT {port}', flush=True)
        else:
            import webbrowser
            url = f'http://127.0.0.1:{port}/'
            if server is not None:
                print('使用期间请保持此窗口打开。退出时请先保存作答，按 Ctrl+C 关闭服务。')
            print('请在浏览器打开 ' + url, flush=True)
            webbrowser.open(url)
        if server is not None:
            run_server(server)


if __name__ == '__main__':
    from updates import diagnostics
    diagnostics.record(logging.INFO, 'launcher started')
    try:
        main()
    except Exception as exc:
        diagnostics.record(logging.ERROR, 'launcher failed', exc)
        if log := diagnostics.log_path():
            print('ZHIXU_LOG '+log, flush=True)
        if os.getenv('STUDY_WINDOW') != '1':
            print('题库服务启动失败。若目录不可写，'+diagnostics.ADMIN, flush=True)
            if log:
                print('请将此日志文件发送给开发者：'+log, flush=True)
        raise
