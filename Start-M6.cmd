@echo off
setlocal
set "PATH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin;%PATH%"
cd /d "%~dp0" || exit /b 1
"..\.runtime\m6py\Scripts\python.exe" -X utf8 -m scripts.m6_local
if errorlevel 1 pause
