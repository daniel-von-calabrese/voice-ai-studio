@echo off
title Stop Voice AI Studio (Free V100 VRAM)

echo [1/3] Stopping llama-server.exe (~18 GB VRAM)...
taskkill /F /IM llama-server.exe /T >nul 2>&1
if %errorlevel%==0 (
    echo   - llama-server.exe stopped.
) else (
    echo   - llama-server.exe was not running.
)

echo [2/3] Stopping Voice AI Studio (port 8000 and console windows)...
taskkill /F /FI "WINDOWTITLE eq VoiceAI*" /T >nul 2>&1
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue; Write-Host ('  - FastAPI server (PID ' + $_ + ') stopped.') }"
del "%TEMP%\voiceai_browser.flag" 2>nul

echo [3/3] Checking Tesla V100 VRAM usage...
timeout /t 2 /nobreak >nul
nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total --format=csv,noheader

echo.
echo Done! Check the used VRAM above.
pause