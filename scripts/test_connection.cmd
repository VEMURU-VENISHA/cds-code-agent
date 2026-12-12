@echo off
setlocal enabledelayedexpansion
pushd "%~dp0.."

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found at "%CD%\.venv". Run scripts\setup.cmd first.
    popd
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python executable not found at "%CD%\.venv\Scripts\python.exe". Run scripts\setup.cmd first.
    popd
    exit /b 1
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment.
    popd
    exit /b 1
)

set "PYTHONPATH=%CD%\backend"
set "TARGET_CDS=I_SALESDOCUMENT"
set "EXTRA_FLAGS="
set "FIRST=%~1"
if not "!FIRST!"=="" (
    if not "!FIRST:~0,1!"=="-" (
        set "TARGET_CDS=%~1"
        shift
    )
)
:parse_args
if "%~1"=="" goto :args_done
set "EXTRA_FLAGS=!EXTRA_FLAGS! %1"
shift
goto :parse_args
:args_done

echo [INFO] Project Root : "%CD%"
echo [INFO] Target CDS   : %TARGET_CDS%!EXTRA_FLAGS!
echo [INFO] Executing read-only SAP S3D ADT smoke test...

".venv\Scripts\python.exe" -u -m app.connectors.cli_check --cds "%TARGET_CDS%"!EXTRA_FLAGS!
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo [ERROR] S3D connection/retrieval check failed with exit code %RC%.
) else (
    echo [OK] S3D connection/retrieval check completed with exit code 0.
)

popd
exit /b %RC%
