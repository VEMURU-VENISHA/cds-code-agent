@echo off
setlocal
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYTHONPATH=%ROOT%\backend"
if "%~1"=="" (
    set "TARGET=VBRK"
) else (
    set "TARGET=%~1"
)
"%ROOT%\.venv\Scripts\python.exe" -m app.connectors.ddic_diagnostic %TARGET%
endlocal
