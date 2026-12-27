@echo off
setlocal
cd /d "%~dp0"
py -3.12 --version >nul 2>nul && (set PYV=-3.12) || (set PYV=-3)
py %PYV% -m sentinel --uninstall-app
endlocal
