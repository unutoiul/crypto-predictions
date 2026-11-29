@echo off
setlocal
echo ================================
echo Crypto Correlation System Setup
echo ================================
echo.

echo [1/4] Setting up Python backend...
cd /d "%~dp0backend"
if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 goto :error
)

echo Installing Python dependencies...
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo [2/4] Setting up environment files...
if not exist .env (
    copy .env.example .env >nul
    echo Created backend\.env
)

cd /d "%~dp0frontend"
if not exist .env (
    copy .env.example .env >nul
    echo Created frontend\.env
)

echo.
echo [3/4] Installing frontend dependencies...
call npm install
if errorlevel 1 goto :error

echo.
echo [4/4] Running the backend tests...
cd /d "%~dp0backend"
venv\Scripts\python.exe -m pytest
if errorlevel 1 (
    echo.
    echo Some tests failed - see the output above.
)

echo.
echo ================================
echo Setup complete. Next steps:
echo ================================
echo.
echo   start.bat            starts the backend and the web app and opens the browser
echo.
echo   In the web app:
echo     1. Data Download       - download the research data sets
echo     2. Lag Analysis        - see which coins react to Bitcoin with a delay
echo     3. Training ^& Backtest - train the models and test the strategy
echo     4. Live Dashboard      - watch the trained models on live prices
echo.
echo   Command line:  cd backend ^&^& venv\Scripts\python -m crypto_compare --help
echo.
pause
exit /b 0

:error
echo.
echo Setup failed - see the message above.
pause
exit /b 1
