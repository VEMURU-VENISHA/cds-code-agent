@echo off
setlocal enabledelayedexpansion
pushd "%~dp0.."

set "DIAGNOSTIC=0"
if /i "%~1"=="--diagnostic" set "DIAGNOSTIC=1"

set "ST_OFFLINE=NOT_RUN"
set "ST_AUDIT=NOT_RUN"
set "ST_BUILD=NOT_RUN"
set "ST_LIVE_CONN=NOT_RUN"
set "ST_LIVE_DDIC=NOT_RUN"
set "ST_LIVE_CAND=NOT_RUN"
set "ST_LIVE_PYTEST=NOT_RUN"
set "ST_LIVE_CUBE=NOT_RUN"

set "HAS_FAILURE=0"

echo ============================================================
echo SAP CDS Cube Generation Agent - Full Verification Suite
echo ============================================================
if "%DIAGNOSTIC%"=="1" (
    echo Mode: DIAGNOSTIC ^(executes all stages and prints full summary^)
) else (
    echo Mode: FAIL-FAST ^(use --diagnostic to run all stages^)
)
echo.

echo [1/7] Running offline backend pytest suite...
call scripts\run_tests.cmd
set "OFFLINE_RC=%ERRORLEVEL%"
if "%OFFLINE_RC%"=="0" (
    set "ST_OFFLINE=PASS"
) else (
    set "ST_OFFLINE=FAIL"
    set "HAS_FAILURE=1"
    if "%DIAGNOSTIC%"=="0" goto :summary
)

echo.
echo [2/7] Running frontend security audit ^(npm audit^)...
pushd frontend
call npm audit --omit=dev
set "AUDIT_DEV_RC=%ERRORLEVEL%"
call npm audit
set "AUDIT_ALL_RC=%ERRORLEVEL%"
if "%AUDIT_DEV_RC%"=="0" if "%AUDIT_ALL_RC%"=="0" (
    set "ST_AUDIT=PASS"
) else (
    if "%AUDIT_DEV_RC%"=="0" (
        set "ST_AUDIT=WARNING"
    ) else (
        set "ST_AUDIT=FAIL"
        set "HAS_FAILURE=1"
        if "%DIAGNOSTIC%"=="0" (
            popd
            goto :summary
        )
    )
)

echo.
echo [3/7] Running frontend production build ^(npm run build^)...
call npm run build
set "BUILD_RC=%ERRORLEVEL%"
popd
if "%BUILD_RC%"=="0" (
    set "ST_BUILD=PASS"
) else (
    set "ST_BUILD=FAIL"
    set "HAS_FAILURE=1"
    if "%DIAGNOSTIC%"=="0" goto :summary
)

echo.
echo [4/7] Running live S3D connection, metadata, and DDIC verification...
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: .venv\Scripts\python.exe not found. Run scripts\setup.cmd first.
    set "ST_LIVE_CONN=FAIL"
    set "ST_LIVE_DDIC=NOT_RUN"
    set "HAS_FAILURE=1"
    goto :summary
)
call scripts\test_connection.cmd I_SALESDOCUMENT --summary
set "LIVE_CONN_RC=%ERRORLEVEL%"
if "%LIVE_CONN_RC%"=="0" (
    set "ST_LIVE_CONN=PASS"
    set "ST_LIVE_DDIC=PASS"
) else (
    set "ST_LIVE_CONN=FAIL"
    set "ST_LIVE_DDIC=FAIL"
    set "HAS_FAILURE=1"
    if "%DIAGNOSTIC%"=="0" goto :summary
)

echo.
echo [5/7] Running live S3D Basic CDS candidate discovery check...
call scripts\test_connection.cmd I_SALESDOCUMENT --find-candidates --summary
set "LIVE_CAND_RC=%ERRORLEVEL%"
if "%LIVE_CAND_RC%"=="0" (
    set "ST_LIVE_CAND=PASS"
) else (
    set "ST_LIVE_CAND=FAIL"
    set "HAS_FAILURE=1"
    if "%DIAGNOSTIC%"=="0" goto :summary
)

echo.
echo [6/7] Running full live-enabled READ-ONLY pytest suite...
call scripts\run_live_tests.cmd
set "LIVE_PYTEST_RC=%ERRORLEVEL%"
if "%LIVE_PYTEST_RC%"=="0" (
    set "ST_LIVE_PYTEST=PASS"
) else (
    set "ST_LIVE_PYTEST=FAIL"
    set "HAS_FAILURE=1"
    if "%DIAGNOSTIC%"=="0" goto :summary
)

echo.
echo [7/7] Running live READ-ONLY Cube Generation E2E stage ^(Sales + Procurement^)...
call scripts\test_cube_generation.cmd --live
set "LIVE_CUBE_RC=%ERRORLEVEL%"
if "%LIVE_CUBE_RC%"=="0" (
    set "ST_LIVE_CUBE=PASS"
) else (
    set "ST_LIVE_CUBE=FAIL"
    set "HAS_FAILURE=1"
)

:summary
echo.
echo ============================================================
echo Verification Stage Summary
echo ============================================================
echo   1. Offline Backend Tests           : !ST_OFFLINE!
echo   2. Frontend Security Audit         : !ST_AUDIT!
echo   3. Frontend Production Build       : !ST_BUILD!
echo   4. Live S3D Connection ^& DDIC      : !ST_LIVE_CONN! / !ST_LIVE_DDIC!
echo   5. Live Basic CDS Candidate Search : !ST_LIVE_CAND!
echo   6. Full Live-Enabled Test Suite    : !ST_LIVE_PYTEST!
echo   7. Live Read-Only Cube E2E Stage   : !ST_LIVE_CUBE!
echo ============================================================

popd
if "%HAS_FAILURE%"=="1" (
    exit /b 1
)
exit /b 0
