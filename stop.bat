@echo off
echo Stopping Voice AI Studio...

:: 1. Спира llama-server.exe и неговия конзолен прозорец
taskkill /F /IM llama-server.exe /T >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq VoiceAI_LLM*" /T >nul 2>&1

:: 2. Спира Python сървъра на порт 8000 и неговия конзолен прозорец
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a /T >nul 2>&1
)
taskkill /F /FI "WINDOWTITLE eq VoiceAI_App*" /T >nul 2>&1

echo Checking GPU VRAM...
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader
pause
