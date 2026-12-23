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
rem Intent: no python3.12.exe in %USERPROFILE%\.local\bin and no Windows registry entry, which would outlive Uninstall.
set "UV_PYTHON_INSTALL_BIN=0"
set "UV_PYTHON_INSTALL_REGISTRY=0"
set "UV_NO_CONFIG=1"
set "NO_COLOR=1"
set "VIRTUAL_ENV="
set "CONDA_PREFIX="
set "PYTHONHOME="
set "PYTHONPATH="
set "PIP_INDEX_URL="
set "UV_INDEX_URL="
rem Intent: trust the certificates Windows trusts, as Edge does. uv's own list (its default) fails on networks that
rem inspect HTTPS with the institute's own certificate, as many managed networks do.
set "UV_TLS_CA_STORE=system"
set "LOGDIR=%USERPROFILE%\.everyome\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "LOG=%LOGDIR%\setup.log"
set /p VERSION=<"%HERE%version.txt"
echo.>>"%LOG%"
echo == Everyome setup %DATE% %TIME% (installer for Everyome %VERSION%) %* ==>>"%LOG%"
call :proxy
rem Intent: what the network allows, in the log for whoever helps (curl.exe uses Windows' own certificates and proxy).
for %%U in (https://github.com https://pypi.org) do curl.exe -sS -o nul -m 15 -w "reach %%U: HTTP %%{http_code}\n" %%U >>"%LOG%" 2>&1
rem Intent: an IT policy that stops programs running from the user's own folders stops uv.exe; say so plainly.
"%HERE%uv.exe" --version >>"%LOG%" 2>&1 || goto blocked

rem Intent: an open Everyome holds its files, which Windows won't let uv replace; ask it to quit first.
curl.exe -s -m 3 -X POST -H "x-everyome: quit" http://127.0.0.1:8777/api/quit >nul 2>&1 && timeout /t 3 /nobreak >nul

if /i "%~1"=="--update" goto update

echo Getting Python...
call :python || goto nopython
echo Making Everyome's own environment...
"%HERE%uv.exe" venv --allow-existing --python "%PY%" --python-preference %PREF% "%HERE%env" >>"%LOG%" 2>&1 || goto failed
rem Intent: EVERYOME_SPEC (only for testing an unreleased Everyome, e.g. a wheel built from the branch) replaces it.
set "SPEC=everyome[all,window]>=%VERSION%"
if defined EVERYOME_SPEC set "SPEC=%EVERYOME_SPEC%"
echo Installing Everyome and its analyses (a few minutes)...
"%HERE%uv.exe" pip install --python "%HERE%env\Scripts\python.exe" "%SPEC%" >>"%LOG%" 2>&1 || goto failed
exit /b 0

:update
echo Updating Everyome. Your projects and lab book aren't touched; jobs on the cluster keep running.
echo.
if exist "%HERE%env\Scripts\python.exe" goto upgrade
call :python || goto nopython
"%HERE%uv.exe" venv --allow-existing --python "%PY%" --python-preference %PREF% "%HERE%env" || goto failed
:upgrade
"%HERE%uv.exe" pip install --python "%HERE%env\Scripts\python.exe" --upgrade "everyome[all,window]" || goto failed
echo.
echo Everyome is up to date. Opening it again...
rem Intent: the page's Update button and the Start menu item both end with Everyome open, as the user left it.
start "" /D "%USERPROFILE%" "%HERE%env\Scripts\pythonw.exe" -X utf8 -m everyome --window
timeout /t 5 /nobreak >nul
exit /b 0

:failed
echo.
echo Setting up Everyome didn't finish while installing it from pypi.org. Check the internet connection and try
echo "Update Everyome" in the Start menu.
echo Details: %LOG%
if /i "%~1"=="--update" pause
exit /b 1

:nopython
echo.
echo Everyome couldn't download Python (from github.com), and found no Python 3.10 to 3.13 already on this computer.
echo If your network blocks github.com or needs a proxy, ask IT; or install Python 3.12 (python.org, or your
echo organisation's software centre), then choose "Update Everyome" in the Start menu.
echo Details: %LOG%
if /i "%~1"=="--update" pause
exit /b 3

:blocked
echo.
echo Windows didn't let Everyome's setup tool run (%HERE%uv.exe). On a managed computer this is usually an IT
echo policy against programs in your own folders; ask IT to allow that folder, then choose "Update Everyome".
echo Details: %LOG%
if /i "%~1"=="--update" pause
exit /b 2

rem Sets PY and PREF: Everyome's own Python 3.12 if it downloads, otherwise a Python 3.10 to 3.13 already here.
:python
set "PY=3.12"
set "PREF=only-managed"
"%HERE%uv.exe" python install 3.12 >>"%LOG%" 2>&1 && exit /b 0
echo Downloading Python failed; looking for one already on this computer.>>"%LOG%"
set "PY="
rem Intent: through a file, not for /f, which mangles a quoted program path followed by quoted arguments.
"%HERE%uv.exe" python find --python-preference only-system ">=3.10,<3.14" >"%HERE%found-python.txt" 2>>"%LOG%" || exit /b 1
set /p PY=<"%HERE%found-python.txt"
if not defined PY exit /b 1
set "PREF=only-system"
echo Using the Python already here: %PY%>>"%LOG%"
exit /b 0

rem uv doesn't read Windows' proxy setting; pass on a plain one (host:port). A proxy script (PAC) can't be passed on.
:proxy
if defined HTTPS_PROXY exit /b 0
set "IS=HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"
set "PE="
set "PS="
for /f "tokens=3" %%A in ('reg query "%IS%" /v ProxyEnable 2^>nul ^| find "ProxyEnable"') do set "PE=%%A"
if not "%PE%"=="0x1" exit /b 0
for /f "tokens=3" %%A in ('reg query "%IS%" /v ProxyServer 2^>nul ^| find "ProxyServer"') do set "PS=%%A"
if not defined PS exit /b 0
echo %PS%| find "=" >nul && exit /b 0
set "HTTPS_PROXY=http://%PS%"
set "HTTP_PROXY=http://%PS%"
echo Using the Windows proxy setting %PS%>>"%LOG%"
exit /b 0
