@echo off
setlocal
title XiaoVox - One-Click Installer
cd /d "%~dp0"

echo ==================================================
echo   XiaoVox - Windows One-Click Setup
echo ==================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Installation failed. Review the output above.
    pause
    exit /b 1
)

echo.
echo You can now double-click start_xiaovox.bat to launch XiaoVox.
pause
endlocal
