@echo off
rem Double-click this on Windows. The first run installs AllSpeak.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 start.py %*
    goto :eof
)
where python >nul 2>nul
if %errorlevel%==0 (
    python start.py %*
    goto :eof
)
echo Python 3 is required. Install it from https://www.python.org/downloads/ and run this again.
pause
