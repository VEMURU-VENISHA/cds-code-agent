@echo off
setlocal
pushd "%~dp0.."

if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else (
    echo [INFO] .venv not found; using system Python. Run scripts\setup.cmd to create an isolated .venv.
)
set "PYTHONPATH=%CD%\backend"

echo [INFO] Starting FastAPI Backend on http://127.0.0.1:8000 ...
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --app-dir backend
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
