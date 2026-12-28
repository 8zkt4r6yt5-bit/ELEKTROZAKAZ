@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto folder_error

title ELEKTROZAKAZ startup
echo Starting ElektroZakaz...
echo Startup log: startup.log
echo. > startup.log

if not exist "data" mkdir "data"
if not exist "uploads" mkdir "uploads"

set "PY_CMD="
where python >nul 2>nul
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto python_found
where py >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"
if defined PY_CMD goto python_found
goto python_error

:python_found
echo Python launcher: %PY_CMD%
echo Python launcher: %PY_CMD% >> startup.log
%PY_CMD% --version >> startup.log 2>&1
if errorlevel 1 goto python_error

if exist ".venv\Scripts\python.exe" goto env_ready
echo Creating virtual environment...
%PY_CMD% -m venv ".venv" >> startup.log 2>&1
if errorlevel 1 goto venv_error

:env_ready
echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "requirements.txt" >> startup.log 2>&1
if errorlevel 1 goto requirements_error

echo Starting server...
echo Starting server... >> startup.log
".venv\Scripts\python.exe" -m app.main >> startup.log 2>&1
if errorlevel 1 goto app_error
goto finish

:folder_error
echo ERROR: Cannot open application folder.
goto stop

:python_error
echo ERROR: Python 3 was not found or could not run.
echo Install Python 3.10 or newer, then run this file again.
goto stop

:venv_error
echo ERROR: Could not create the Python virtual environment.
goto show_log

:requirements_error
echo ERROR: Dependency installation failed.
goto show_log

:app_error
echo ERROR: The application stopped with an error.
goto show_log

:show_log
echo.
echo Last log lines are in startup.log in this folder.
type startup.log
goto stop

:stop
echo.
pause
goto finish

:finish
endlocal
