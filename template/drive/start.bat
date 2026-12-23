@echo off
rem Survival Drive: start on Windows. Double-click this file. Keep the black window open; closing it stops everything.
rem Everything runs from the drive (bin\windows-x86_64\); nothing is installed.
chcp 65001 >nul
title Survival Drive
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set "PYTHONPYCACHEPREFIX=%TEMP%\survival-drive-pycache"
set "PY=%~dp0bin\windows-x86_64\python\python.exe"
if not exist "%PY%" (
  echo Pro tento pocitac nejsou na disku programy. / No programs for this computer on the drive.
  pause
  exit /b 1
)
"%PY%" "%~dp0builder\template\drive\launch.py" %*
echo.
echo Survival Drive skoncil. Okno muzete zavrit. / Survival Drive stopped. You can close this window.
pause
