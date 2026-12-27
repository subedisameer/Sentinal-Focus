@echo off
setlocal
cd /d "%~dp0"
py -3.12 --version >nul 2>nul && (set PYV=-3.12) || (set PYV=-3)
echo Restoring Windows proxy settings...
py %PYV% -m sentinel --repair
echo Done. Your internet should work normally again.
pause
endlocal
