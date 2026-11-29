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
echo     1. Data Download   - download the one-minute price history of the coins
echo     2. Analysis        - study what coins do after large Bitcoin moves
echo     3. Training        - rank the patterns on months they were not fitted to
echo     4. Backtest        - build and test a stop and three targets for chosen patterns
echo     5. Live Dashboard  - watch the strategy's signals on live prices
echo.
pause
exit /b 0

:error
echo.
echo Setup failed - see the message above.
pause
exit /b 1
