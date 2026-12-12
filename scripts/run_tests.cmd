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

echo [INFO] Running offline unit and integration tests with pytest...
python -m pytest backend\tests -v
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
