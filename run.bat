@echo off
chcp 65001 >nul
title Voice AI Studio (Tesla V100)

echo [1/2] Starting llama-server (port 8080)...
start "VoiceAI_LLM" cmd /k "cd /d C:\Users\DanielKaaaos\llama.cpp-v100\build-v100-cublas\bin\Release && llama-server.exe -m "M:\ollama\blobs\sha256-1194192cf2a187eb02722edcc3f77b11d21f537048ce04b67ccf8ba78863006a" -dev CUDA0 -ngl 99 -fa 1 -b 4096 -ub 2048 -c 32768 -np 1 -ctk q8_0 -ctv q8_0 --cors-origins localhost --host 127.0.0.1 --port 8080"

echo Waiting 12s for Qwen3-14B to load into VRAM...
timeout /t 3 /nobreak >nul

del "%TEMP%\voiceai_browser.flag" 2>nul

echo [2/2] Starting Voice AI Studio (port 8000)...
start "VoiceAI_App" cmd /k "cd /d "C:\Users\DanielKaaaos\PycharmProjects\voice-ai-studio"	&& set CUDA_VISIBLE_DEVICES=0&& set HF_HOME=M:\huggingface&& set HF_HUB_OFFLINE=1&& set OLLAMA_BASE_URL=http://127.0.0.1:8080/v1/&& set OLLAMA_MODEL=Qwen3-Coder-30B-A3B&& "C:\Users\DanielKaaaos\PycharmProjects\voice-ai-studio\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app"
