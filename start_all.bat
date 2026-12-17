@echo off
setlocal
for %%P in (cpp bili qigumi) do (
  if not exist "%~dp0.venvs\%%P\Scripts\python.exe" (
    echo Missing %%P environment. Run setup_windows.bat first.
    pause
    exit /b 1
  )
)
start "CPP" powershell.exe -NoProfile -NoExit -ExecutionPolicy Bypass -File "%~dp0start_cpp.ps1"
start "Bilibili" powershell.exe -NoProfile -NoExit -ExecutionPolicy Bypass -File "%~dp0start_bili.ps1"
start "Qigumi" powershell.exe -NoProfile -NoExit -ExecutionPolicy Bypass -File "%~dp0start_qigumi.ps1"
call "%~dp0start_dashboard.bat" %*
