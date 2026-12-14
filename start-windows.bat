@echo off
rem Double-click to start RTI Compare. The first start installs what is needed (a few minutes).
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

if exist ".venv\Scripts\python.exe" goto run
echo First start: installing PyQt5 and numpy. This takes a few minutes...
%PY% -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:run
".venv\Scripts\python.exe" butterfly_viewer\rti_compare.py %*
if errorlevel 1 pause
goto :eof

:nopython
echo Python was not found.
echo Install Python from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" during installation, then try again.
pause
goto :eof

:failed
echo.
echo Installation failed. Check your internet connection and try again.
rmdir /s /q .venv
pause
