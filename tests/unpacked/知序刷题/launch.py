import os,sys,time,subprocess,webbrowser,urllib.request,socket
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
os.environ["PYTHONNOUSERSITE"]="1"
port=int(os.getenv("PORT","8765"))
url=f"http://127.0.0.1:{port}/"
def ready():
    try:
        with urllib.request.urlopen(url,timeout=1) as r:return '知序 · 智能刷题' in r.read().decode()
    except Exception:return False
if ready():
    webbrowser.open(url)
    sys.exit()
with socket.socket() as s:
    try:s.bind(('127.0.0.1',port))
    except OSError:raise SystemExit("端口已占用，请退出占用程序或更换 PORT 环境变量。")
print("知序 · 智能刷题\n正在启动，请稍候…\n使用期间请保持此窗口打开。退出时请先保存作答，按 Ctrl+C 关闭服务。",flush=True)
p=subprocess.Popen([sys.executable,'-s','-B','-u','app.py'])
try:
    for _ in range(60):
        if p.poll()!=None:sys.exit(1)
        if ready():
            print("请在浏览器打开 "+url,flush=True)
            webbrowser.open(url)
            break
        time.sleep(.5)
    sys.exit(p.wait())
except KeyboardInterrupt:
    if p.poll() is None:p.terminate()

