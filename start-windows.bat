@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 start.py %*
) else (
  python start.py %*
)
if errorlevel 1 (
  echo.
  echo Start failed. Please install Python 3.10+ from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
)
pause
