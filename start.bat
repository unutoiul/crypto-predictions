@echo off
setlocal
rem Starts the backend API (port 8000) and the web app (port 3000) in two windows.

if not exist "%~dp0backend\venv\Scripts\python.exe" (
    echo The Python environment is missing. Run setup.bat first.
    pause
    exit /b 1
)
if not exist "%~dp0frontend\node_modules" (
    echo The frontend dependencies are missing. Run setup.bat first.
    pause
    exit /b 1
)

start "Crypto backend (port 8000)" /d "%~dp0backend" cmd /k "venv\Scripts\python.exe main.py"
start "Crypto web app (port 3000)" /d "%~dp0frontend" cmd /k "npm run dev"

echo Waiting for the servers to start...
timeout /t 6 /nobreak >nul
start "" http://localhost:3000

echo.
echo Backend:  http://localhost:8000/docs
echo Web app:  http://localhost:3000
echo.
echo Close the two server windows to stop the application.
