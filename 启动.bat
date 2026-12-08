@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  if errorlevel 1 goto fail
  call .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)
call .venv\Scripts\python.exe main.py
exit /b 0

:fail
echo 启动失败。请先安装 Python 3。
pause
exit /b 1
