@echo off
setlocal
title Equipment Inspection
pushd "%~dp0.." || exit /b 1
set "EDGE_ROOT=%CD%\Edge_System"
set "EDGE_VENV=%CD%\venv-edge"
set "PYTHON_PROBE=import struct,sys,tkinter,venv; assert struct.calcsize('P') == 8 and (3,12) <= sys.version_info[:2] <= (3,14)"

if exist "%EDGE_VENV%\Scripts\pythonw.exe" goto launch
echo Preparing the inspection launcher...
py -3.13 -c "%PYTHON_PROBE%" >nul 2>&1
if not errorlevel 1 goto create_from_py
python -c "%PYTHON_PROBE%" >nul 2>&1
if not errorlevel 1 goto create_from_python

set "EDGE_RUNTIME=%EDGE_ROOT%\.edge-runtime"
set "LOCAL_PYTHON=%EDGE_RUNTIME%\python-3.13.17"
if exist "%LOCAL_PYTHON%\python.exe" goto create_from_local
if not exist "%EDGE_RUNTIME%" mkdir "%EDGE_RUNTIME%"
set "INSTALLER=%EDGE_RUNTIME%\python-3.13.17-amd64.exe"
set "INSTALLER_SHA=5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190"
echo Downloading the official Windows Python installer...
curl.exe --fail --location --proto "=https" --proto-redir "=https" --connect-timeout 15 --retry 2 --output "%INSTALLER%" "https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe"
if errorlevel 1 goto failed
certutil.exe -hashfile "%INSTALLER%" SHA256 | findstr.exe /i /x "%INSTALLER_SHA%" >nul
if errorlevel 1 goto failed
start "" /wait "%INSTALLER%" /passive InstallAllUsers=0 Include_launcher=0 Include_pip=1 Include_tcltk=1 Include_test=0 Include_doc=0 AssociateFiles=0 Shortcuts=0 PrependPath=0 "TargetDir=%LOCAL_PYTHON%"
if errorlevel 1 goto failed

:create_from_local
"%LOCAL_PYTHON%\python.exe" -m venv "%EDGE_VENV%"
goto check_venv

:create_from_py
py -3.13 -m venv "%EDGE_VENV%"
goto check_venv

:create_from_python
python -m venv "%EDGE_VENV%"

:check_venv
if errorlevel 1 goto failed
if not exist "%EDGE_VENV%\Scripts\pythonw.exe" goto failed

:launch
start "" "%EDGE_VENV%\Scripts\pythonw.exe" "%EDGE_ROOT%\inspection_launcher.pyw"
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo.
echo Setup could not finish. Check Internet access and use 64-bit Windows.
echo If Python installation is blocked, install Python 3.13 (64-bit) with Tcl/Tk, then reopen this file.
pause
popd
exit /b 1
