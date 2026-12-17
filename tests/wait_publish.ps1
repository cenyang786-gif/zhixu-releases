$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:GH_PROMPT_DISABLED='1'
$gh=Join-Path $env:LOCALAPPDATA 'ZhixuPublisher\gh-2.108.0\bin\gh.exe'
$p=Get-Process -Id 31960 -ErrorAction SilentlyContinue
if($p -and $p.ProcessName -eq 'gh' -and -not $p.WaitForExit(900000)){exit 1}
$login=& $gh api user --jq .login 2>$null
if($login -eq 'cenyang786-gif'){
 & .\.venv\Scripts\python.exe -B publish_github.py
 if($LASTEXITCODE -eq 0){
   & $gh release view v1.3.0 --repo cenyang786-gif/zhixu-releases --json url,assets --jq '.url, .assets[].name'
 }
}
