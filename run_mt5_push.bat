@echo off
cd /d "C:\Projects\FR6_XAUUSD_Automation"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "LOG_DIR=%LOCALAPPDATA%\FR6FX"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "LOG_FILE=%LOG_DIR%\mt5_push.log"
echo ===== %date% %time% ===== >> "%LOG_FILE%"
python mt5_push.py >> "%LOG_FILE%" 2>&1
echo exit code %errorlevel% >> "%LOG_FILE%"
exit /b %errorlevel%
