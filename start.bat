@echo off
chcp 65001 >nul
echo ============================================
echo  Telegram-бот магазин цифровых товаров
echo ============================================
echo.

if not exist venv (
    echo [1/3] Создание виртуального окружения...
    python -m venv venv
    if errorlevel 1 (
        echo ОШИБКА: Не удалось создать venv. Убедитесь, что Python установлен и в PATH.
        pause
        exit /b 1
    )
)

echo [2/3] Активация окружения и установка зависимостей...
call venv\Scripts\activate
pip install --upgrade pip >nul
pip install -r requirements.txt
if errorlevel 1 (
    echo ОШИБКА: Не удалось установить зависимости.
    pause
    exit /b 1
)

if not exist .env (
    echo.
    echo ВНИМАНИЕ: Файл .env не найден!
    echo Скопируйте .env.example в .env и заполните свои данные:
    echo   copy .env.example .env
    echo.
    pause
)

echo [3/3] Запуск бота...
echo.
echo Для остановки нажмите Ctrl+C
echo ============================================
venv\Scripts\python.exe main.py

echo.
echo Бот остановлен.
pause