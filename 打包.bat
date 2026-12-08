@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 没有找到 Python。请先安装 Python 3，再双击这个文件。
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  if errorlevel 1 goto fail
)
call .venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
call .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onefile --name GitPushAuto --add-data "推送规范.md;." --collect-all pywinauto --collect-all comtypes main.py
if errorlevel 1 goto fail
echo.
echo 已生成 dist\GitPushAuto.exe
echo 这个文件可以单独拷走使用。
pause
exit /b 0

:fail
echo 打包失败。
pause
exit /b 1
