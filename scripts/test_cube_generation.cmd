@echo off
setlocal enabledelayedexpansion
pushd "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found. Run scripts\setup.cmd first.
    popd
    exit /b 1
)

set "RUN_LIVE=0"
if /i "%~1"=="--live" set "RUN_LIVE=1"

if "%RUN_LIVE%"=="1" (
    set "PYTHONPATH=%CD%\backend"
    set "ARG2=%~2"
    set "ARG3=%~3"
    if "!ARG2!"=="" (
        echo Running READ-ONLY live S3D Dual-Scenario Cube E2E Suite ^(Sales + Procurement^)...
        ".venv\Scripts\python.exe" -u -m app.connectors.cli_cube_e2e --scenario both
        set "RC=!ERRORLEVEL!"
    ) else if /i "!ARG2!"=="sales" (
        echo Running READ-ONLY live S3D Scenario A ^(Sales Performance Cube^)...
        ".venv\Scripts\python.exe" -u -m app.connectors.cli_cube_e2e --scenario sales
        set "RC=!ERRORLEVEL!"
    ) else if /i "!ARG2!"=="procurement" (
        echo Running READ-ONLY live S3D Scenario B ^(Procurement Performance Cube^)...
        ".venv\Scripts\python.exe" -u -m app.connectors.cli_cube_e2e --scenario procurement
        set "RC=!ERRORLEVEL!"
    ) else (
        echo Running READ-ONLY live S3D Cube Generation E2E runner for !ARG2!...
        if "!ARG3!"=="" (
            ".venv\Scripts\python.exe" -u -m app.connectors.cli_cube_e2e --cds "!ARG2!"
            set "RC=!ERRORLEVEL!"
        ) else (
            ".venv\Scripts\python.exe" -u -m app.connectors.cli_cube_e2e --cds "!ARG2!" --requirement "!ARG3!"
            set "RC=!ERRORLEVEL!"
        )
    )
) else (
    echo Running offline Cube generation, validator, and renderer tests...
    ".venv\Scripts\python.exe" -m pytest backend\tests\test_requirement_and_planning.py backend\tests\test_validators_and_errors.py backend\tests\test_renderer_and_approval.py -v
    set "RC=!ERRORLEVEL!"
)

popd
exit /b %RC%
