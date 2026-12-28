@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if errorlevel 1 goto folder_error

title ЭлектроЗаказ 1.0.9

if not exist "data\NUL" mkdir "data"
if not exist "uploads\NUL" mkdir "uploads"

where python >nul 2>nul
if errorlevel 1 goto python_error

if exist ".venv\Scripts\python.exe" goto env_ready
python -m venv ".venv"
if errorlevel 1 goto venv_error

:env_ready
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --upgrade pip
if errorlevel 1 goto pip_error

".venv\Scripts\python.exe" -m pip install -r "requirements.txt"
if errorlevel 1 goto requirements_error

echo.
echo ЭлектроЗаказ 1.0.9
echo Адрес: http://127.0.0.1:8765
echo Логин: admin
echo Пароль: admin123
echo При первом входе обязательно смените пароль.
echo.
".venv\Scripts\python.exe" -m app.main
if errorlevel 1 goto app_error
goto finish

:folder_error
echo ОШИБКА: не удалось открыть папку приложения.
goto stop

:python_error
echo ОШИБКА: Python не найден. Установите Python 3.10 или новее и включите Add Python to PATH.
goto stop

:venv_error
echo ОШИБКА: не удалось создать виртуальное окружение Python.
goto stop

:pip_error
echo ОШИБКА: не удалось обновить pip.
goto stop

:requirements_error
echo ОШИБКА: не удалось установить зависимости из requirements.txt.
goto stop

:app_error
echo ОШИБКА: приложение завершилось с ошибкой. Проверьте сообщение выше.
goto stop

:stop
echo.
pause

:finish
endlocal
