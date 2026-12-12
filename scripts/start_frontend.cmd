@echo off
setlocal
pushd "%~dp0..\frontend"

if not exist "node_modules" (
    echo [ERROR] frontend\node_modules not found. Run scripts\setup.cmd first.
    popd
    exit /b 1
)

echo [INFO] Starting React + Vite Frontend on http://127.0.0.1:5173 ...
call npm run dev
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
