@echo off
setlocal
pushd "%~dp0.."

if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
set "PYTHONPATH=%CD%\backend"

echo [INFO] Running offline unit and integration tests with pytest...
python -m pytest backend\tests -v
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
