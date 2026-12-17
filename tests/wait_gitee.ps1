$env:PYTHONUTF8='1'
$login=Get-Process -Id 33532 -ErrorAction SilentlyContinue
if($login -and $login.ProcessName -eq 'gitee' -and -not $login.WaitForExit(900000)){exit 1}
& .\.venv\Scripts\python.exe -B create_gitee_repo.py
