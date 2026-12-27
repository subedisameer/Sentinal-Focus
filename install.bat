@echo off
setlocal
cd /d "%~dp0"
echo.
echo  Sentinel setup
echo  --------------
where py >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install Python 3.12 or newer from https://www.python.org/downloads/
  echo  and tick "Add python.exe to PATH", then run this file again.
  pause & exit /b 1
)
py -3.12 --version >nul 2>nul && (set PYV=-3.12) || (set PYV=-3)
py %PYV% -c "import sys; sys.exit(0 if sys.version_info>=(3,12) else 1)"
if errorlevel 1 (
  echo  Sentinel needs Python 3.12 or newer. Please install it from python.org and re-run.
  pause & exit /b 1
)
echo  Closing any Sentinel that's already running, so this install actually takes effect...
rem Goes through Sentinel's own --pre-update (not a raw process kill): it stops any other running
rem copy (either edition, from source or the compiled .exe) AND puts back whatever Windows proxy
rem setting it had, in that order, so there's no moment where the system is left pointed at a
rem now-dead local proxy with no internet until the new version gets around to fixing it.
py %PYV% -m sentinel --pre-update >nul 2>nul
timeout /t 1 /nobreak >nul
rem Installed straight into your own Python, with your own trusted python.exe used to run it.
rem Nothing here creates or runs a second, unsigned copy of python.exe, which is what Windows
rem Smart App Control usually blocks - so this install does not need Smart App Control turned off.
py %PYV% -m pip install --user --upgrade pip >nul
py %PYV% -m pip install --user -r requirements.txt || ( echo Install failed. Check your internet connection. & pause & exit /b 1 )
py %PYV% -m sentinel --version
py %PYV% -m sentinel --shortcuts
py %PYV% -m sentinel --register
echo.
echo  Starting Sentinel. Look for the shield icon at the bottom right of the taskbar.
echo  (On Windows 11, drag it out of the ^ overflow menu to keep it visible.)
echo.
echo  Sentinel is now in your Start menu. Search "Sentinel", right-click it and choose
echo  Pin to Start or Pin to taskbar. It also starts automatically whenever you sign in.
echo.
echo  To remove it later: Settings ^> Apps ^> Installed apps ^> Sentinel ^> Uninstall.
for /f "delims=" %%P in ('py %PYV% -c "import sys,os;sys.stdout.write(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%P"
start "" "%PYW%" "Sentinel.pyw"
endlocal
