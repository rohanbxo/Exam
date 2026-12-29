@echo off
rem Installs or updates Inkling's desktop app. Your documents stay where they are.
setlocal
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"
if not exist "%PYTHON%" if exist "venv\Scripts\python.exe" set "PYTHON=venv\Scripts\python.exe"
if not exist "%PYTHON%" py -3.12 -m venv .venv
if not exist "%PYTHON%" python -m venv .venv
if not exist "%PYTHON%" (
    echo Install Python 3.12 from https://www.python.org, then run this again.
    pause
    exit /b 1
)

"%PYTHON%" -m desktop.install
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
