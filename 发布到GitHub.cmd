@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "GH=%LOCALAPPDATA%\ZhixuPublisher\gh-2.108.0\bin\gh.exe"
"%GH%" api user --jq .login >nul 2>&1
if errorlevel 1 (
  "%GH%" auth login --hostname github.com --git-protocol https --web --skip-ssh-key
  if errorlevel 1 goto done
)
".venv\Scripts\python.exe" -B publish_github.py
:done
pause
