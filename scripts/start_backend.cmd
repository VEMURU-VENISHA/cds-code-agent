@echo off
setlocal
pushd "%~dp0.."

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found. Run scripts\setup.cmd first.
    popd
    exit /b 1
)

call .venv\Scripts\activate.bat
set "PYTHONPATH=%CD%\backend"

echo [INFO] Starting FastAPI Backend on http://127.0.0.1:8000 ...
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --app-dir backend
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
