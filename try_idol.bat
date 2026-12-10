@echo off
rem Try light Idol in the browser (scripts\lite_app.py). Close this window to stop it.
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python.exe scripts\lite_app.py --open %*
pause
