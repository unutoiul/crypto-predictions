@echo off
echo ================================
echo Crypto Prediction System Setup
echo ================================
echo.

echo [1/4] Setting up Python backend...
cd backend
if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
)

echo Activating virtual environment...
call venv\Scripts\activate

echo Installing Python dependencies...
pip install -r requirements.txt

echo.
echo [2/4] Setting up environment files...
if not exist .env (
    copy .env.example .env
    echo Created backend\.env
)

cd ..\frontend
if not exist .env (
    copy .env.example .env
    echo Created frontend\.env
)

echo.
echo [3/4] Installing frontend dependencies...
call npm install

echo.
echo [4/4] Setup complete!
echo.
echo ================================
echo Next Steps:
echo ================================
echo.
echo 1. Train the models (required before first run):
echo    cd backend
echo    venv\Scripts\activate
echo    python ..\scripts\train_models.py
echo.
echo 2. Start the backend:
echo    cd backend
echo    venv\Scripts\activate
echo    python api\main.py
echo.
echo 3. Start the frontend (in new terminal):
echo    cd frontend
echo    npm run dev
echo.
echo 4. Open browser to http://localhost:5173
echo.
echo ================================
pause
