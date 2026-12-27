@echo off
setlocal
cd /d "%~dp0"
py -3.12 --version >nul 2>nul && (set PYV=-3.12) || (set PYV=-3)
for /f "delims=" %%P in ('py %PYV% -c "import sys,os;sys.stdout.write(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%P"
start "" "%PYW%" "Sentinel.pyw"
endlocal
