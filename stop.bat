@echo off
chcp 65001 >nul
title Stop Voice AI Studio (Free V100 VRAM)

echo [1/3] Stopping llama-server.exe (~18 GB VRAM)...
taskkill /F /IM llama-server.exe 2>nul
if %errorlevel%==0 (
    echo   -> llama-server.exe stopped.
) else (
    echo   -> llama-server.exe was not running.
)

echo [2/3] Stopping Voice AI Studio (port 8000)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a 2>nul
    echo   -> FastAPI server (PID %%a) stopped.
)

echo [3/3] Checking Tesla V100 VRAM usage...
timeout /t 2 /nobreak >nul
nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total --format=csv,noheader

echo.
echo Done! V100 VRAM is clean.
pause
