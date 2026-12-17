@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_webui.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Start failed. See the error above.
pause
exit /b %RESULT%
