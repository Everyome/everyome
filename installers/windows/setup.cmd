@echo off
rem Everyome for Windows: set up, repair or update Everyome's own Python with the uv next to this file.
rem   setup.cmd            first install (run by Everyome-Setup.exe): at least this installer's Everyome version
rem   setup.cmd --update   newest Everyome from PyPI, then opens it (the "Update Everyome" Start menu item and the
rem                        Update button in Everyome, core/updates.py); also repairs
rem Everything goes in this folder (python\, env\, cache\); nothing needs an administrator. The log is
rem %USERPROFILE%\.everyome\logs\setup.log. Created by Helen R Horkan PhD. GPL-3.0-or-later.
setlocal
set "HERE=%~dp0"
rem Intent: uv keeps everything here and ignores any Python, conda or uv setup the user has for their own work.
set "UV_PYTHON_INSTALL_DIR=%HERE%python"
set "UV_CACHE_DIR=%HERE%cache"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_NO_CONFIG=1"
set "NO_COLOR=1"
set "VIRTUAL_ENV="
set "CONDA_PREFIX="
set "PYTHONHOME="
set "PYTHONPATH="
set "PIP_INDEX_URL="
set "UV_INDEX_URL="
set "LOGDIR=%USERPROFILE%\.everyome\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "LOG=%LOGDIR%\setup.log"
set /p VERSION=<"%HERE%version.txt"
echo.>>"%LOG%"
echo == Everyome setup %DATE% %TIME% (installer for Everyome %VERSION%) %* ==>>"%LOG%"

rem Intent: an open Everyome holds its files, which Windows won't let uv replace; ask it to quit first.
curl.exe -s -m 3 -X POST -H "x-everyome: quit" http://127.0.0.1:8777/api/quit >nul 2>&1 && timeout /t 3 /nobreak >nul

if /i "%~1"=="--update" goto update

echo Getting Python...
"%HERE%uv.exe" python install 3.12 >>"%LOG%" 2>&1 || goto failed
echo Making Everyome's own environment...
"%HERE%uv.exe" venv --allow-existing --python 3.12 "%HERE%env" >>"%LOG%" 2>&1 || goto failed
rem Intent: EVERYOME_SPEC (only for testing an unreleased Everyome, e.g. a wheel built from the branch) replaces it.
set "SPEC=everyome[all,window]>=%VERSION%"
if defined EVERYOME_SPEC set "SPEC=%EVERYOME_SPEC%"
echo Installing Everyome and its analyses (a few minutes)...
"%HERE%uv.exe" pip install --python "%HERE%env\Scripts\python.exe" "%SPEC%" >>"%LOG%" 2>&1 || goto failed
exit /b 0

:update
echo Updating Everyome. Your projects and lab book aren't touched; jobs on the cluster keep running.
echo.
"%HERE%uv.exe" python install 3.12 || goto failed
"%HERE%uv.exe" venv --allow-existing --python 3.12 "%HERE%env" || goto failed
"%HERE%uv.exe" pip install --python "%HERE%env\Scripts\python.exe" --upgrade "everyome[all,window]" || goto failed
echo.
echo Everyome is up to date. Opening it again...
rem Intent: the page's Update button and the Start menu item both end with Everyome open, as the user left it.
start "" /D "%USERPROFILE%" "%HERE%env\Scripts\pythonw.exe" -X utf8 -m everyome --window
timeout /t 5 /nobreak >nul
exit /b 0

:failed
echo.
echo Setting up Everyome didn't finish. Check the internet connection and try "Update Everyome" in the Start menu.
echo Details: %LOG%
if /i "%~1"=="--update" pause
exit /b 1
