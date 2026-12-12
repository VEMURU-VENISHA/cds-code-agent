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
set "SAP_RUN_LIVE_TESTS=true"

echo [INFO] Running full pytest suite with opt-in live READ-ONLY S3D tests...
python -m pytest backend\tests -v
set "RC=%ERRORLEVEL%"

set "SAP_RUN_LIVE_TESTS="
popd
exit /b %RC%
