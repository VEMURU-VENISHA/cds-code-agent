@echo off
setlocal enabledelayedexpansion

echo ============================================================
echo SAP S/4HANA CDS Cube Generation Agent - Setup (Windows CMD)
echo ============================================================

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js is not installed or not in PATH.
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm is not installed or not in PATH.
    exit /b 1
)

if not exist ".venv" (
    echo [INFO] Creating Python virtual environment in .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
) else (
    echo [INFO] Using existing .venv virtual environment.
)

call .venv\Scripts\activate.bat
if errorlevel 1 (
    echo [ERROR] Failed to activate .venv.
    exit /b 1
)

echo [INFO] Upgrading pip and installing backend dependencies...
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install backend dependencies.
    exit /b 1
)
python -c "from google import genai; from google.genai import types" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] google-genai SDK import failed after installation. Check for conflicting google packages.
    exit /b 1
)

if not exist ".env" (
    echo [INFO] Copying .env.example to .env...
    copy .env.example .env >nul
    echo [ACTION REQUIRED] Edit .env with your S3D SAP_BASE_URL, SAP_CLIENT, credentials, and GEMINI_API_KEY.
)

if not exist "data" mkdir data

echo [INFO] Installing frontend dependencies...
pushd frontend
call npm install
if errorlevel 1 (
    popd
    echo [ERROR] Failed to install frontend dependencies.
    exit /b 1
)
popd

echo ============================================================
echo Setup completed. Run scripts\start_backend.cmd and
echo scripts\start_frontend.cmd in separate CMD windows.
echo ============================================================
endlocal
