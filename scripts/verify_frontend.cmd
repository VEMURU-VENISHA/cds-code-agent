@echo off
setlocal
pushd "%~dp0..\frontend"

echo [INFO] Checking Node.js and npm versions...
call node --version
call npm --version

echo [INFO] Synchronizing package-lock.json and installing dependencies (esbuild ^0.25.0)...
call npm install
if errorlevel 1 (
    echo [ERROR] npm install failed.
    popd
    exit /b 1
)

echo [INFO] Running npm audit...
call npm audit
if errorlevel 1 (
    echo [WARN] npm audit returned non-zero status. Review findings above.
)

echo [INFO] Running TypeScript compilation and Vite production build...
call npm run build
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
