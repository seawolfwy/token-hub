@echo off
echo ========================================
echo   TokenHub - Starting Server
echo ========================================

cd /d "%~dp0"

REM Check .env file
if not exist ".env" (
    echo [ERROR] .env file not found!
    echo Please copy .env.example to .env and fill in your credentials.
    pause
    exit /b 1
)

REM Create database directory
if not exist "database" mkdir database

REM Start the server
echo [INFO] Starting server on http://localhost:8000
echo [INFO] API docs: http://localhost:8000/docs
echo [INFO] Press Ctrl+C to stop
echo.

"C:\Users\seawo\AppData\Local\Programs\Python\Python313\python.exe" -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

pause
