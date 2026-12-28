@echo off
chcp 65001 >nul
cd /d "%~dp0"
title ЭлектроЗаказ 1.0.9
if not exist data mkdir data
if not exist uploads mkdir uploads
where python >nul 2>&1 || (echo Нужен Python 3.10+ & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  if errorlevel 1 (echo Ошибка создания venv & pause & exit /b 1)
  call .venv\Scripts\activate.bat
  python -m pip install -U pip
  if errorlevel 1 (echo Ошибка pip & pause & exit /b 1)
  python -m pip install -r requirements.txt
  if errorlevel 1 (echo Ошибка установки зависимостей & pause & exit /b 1)
) else (
  call .venv\Scripts\activate.bat
)
echo.
echo  ЭлектроЗаказ 1.0.9
echo  http://127.0.0.1:8765
echo  Логин: admin / admin123  (смените пароль сразу)
echo.
python -m app.main
if errorlevel 1 pause
