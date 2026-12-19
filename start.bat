@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==========================================
echo  文化活动策划和报名助手 (#24)
echo ==========================================

if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
    set "line=%%A"
    if not "!line:~0,1!"=="#" if not "%%A"=="" set "%%A=%%B"
  )
)

if "%HOST%"=="" set HOST=127.0.0.1
if "%PORT%"=="" set PORT=3053

if not exist ".venv" (
  echo [1/3] 创建 Python 虚拟环境...
  python -m venv .venv
)
call ".venv\Scripts\activate.bat"

echo [2/3] 安装依赖...
python -m pip install --disable-pip-version-check -r requirements.txt -q

echo [3/3] 启动服务...
echo   访问地址: http://%HOST%:%PORT%/
echo   健康检查: http://%HOST%:%PORT%/api/health
python server.py --host %HOST% --port %PORT%
