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

set "TARGET_CDS=%~1"
if "%TARGET_CDS%"=="" set "TARGET_CDS=I_SALESDOCUMENT"

echo [INFO] Testing live DDIC metadata resolution on %TARGET_CDS% (read-only)...
python -m app.connectors.cli_check --cds "%TARGET_CDS%"
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
