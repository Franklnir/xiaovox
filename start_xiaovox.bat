@echo off
setlocal
title XiaoVox Launcher
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [XiaoVox] Virtual environment not found. Running install.bat first...
    call "%~dp0install.bat"
    if errorlevel 1 exit /b 1
)

set "XIAOVOX_LOCALE=en_US"
set "XIAOVOX_LANG=en_US"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo [XiaoVox] Launching XiaoVox Desktop App...
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo [XiaoVox] Application exited with an error.
    pause
)
endlocal
