@echo off
rem Installs or updates Inkling's desktop app. Your documents stay where they are.
setlocal
cd /d "%~dp0"

rem An environment stops working when the Python it was made with is removed, so try each one.
set "PYTHON="
set "OPTIONS="
for %%E in (.venv venv) do if not defined PYTHON call :use_if_working %%E
if defined PYTHON goto install

echo Setting up Python for Inkling. This can take a minute.
if exist .venv (
    echo The one in this folder no longer works, so it is set aside.
    ren .venv ".venv-old-%RANDOM%"
)
if exist .venv (
    echo The folder .venv is in use. Close the terminals that use it, then run this again.
    goto failed
)
rem A new environment can bring a newer search index, which an older one couldn't read.
set "OPTIONS=--back-up"
for %%P in ("py -3.12" "py -3.13" "py -3" "python") do if not defined PYTHON (
    %%~P -m venv .venv >nul 2>nul
    call :use_if_working .venv
)
if not defined PYTHON (
    echo Inkling needs Python. Install Python 3.12 from https://www.python.org, then run this again.
    goto failed
)

:install
"%PYTHON%" -m desktop.install %OPTIONS%
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%

:failed
echo.
pause
exit /b 1

:use_if_working
if not exist "%~1\Scripts\python.exe" exit /b
"%~1\Scripts\python.exe" -m pip --version >nul 2>nul && set "PYTHON=%~1\Scripts\python.exe"
exit /b
