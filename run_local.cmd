@echo off
REM Double-click to start Stock Bot locally (runs run_local.ps1, no execution-policy change needed)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_local.ps1" %*
echo.
pause
