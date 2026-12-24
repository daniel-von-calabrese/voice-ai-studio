@echo off
chcp 65001 >nul
title Voice AI Studio (Tesla V100)

echo [1/2] Starting llama-server (port 8080)...
start "llama-server (V100 cuBLAS)" cmd /k "cd /d C:\Users\DanielKaaaos\llama.cpp-v100\build-v100-cublas\bin\Release && llama-server.exe -m "M:\ollama\blobs\sha256-6335adf2028978aee1cd610abcb7047e9b882ad2ebb8214ceee799fd3ddf423b" -dev CUDA0 -ngl 99 -fa 1 -c 32768 -ctk q8_0 -ctv q8_0 --cors-origins localhost --host 127.0.0.1 --port 8080"

echo Waiting 12s for Qwen3-14B to load into VRAM...
timeout /t 3 /nobreak >nul

echo [2/2] Starting Voice AI Studio (port 8000)...
start "Voice AI Studio (FastAPI)" cmd /k "cd /d "C:\Users\DanielKaaaos\PycharmProjects\voice-ai-studio"	&& set CUDA_VISIBLE_DEVICES=0&& set HF_HOME=M:\huggingface&& set HF_HUB_OFFLINE=1&& set OLLAMA_BASE_URL=http://127.0.0.1:8080/v1/&& set OLLAMA_MODEL=qwen3:14b-q8_0&& "C:\Users\DanielKaaaos\PycharmProjects\voice-ai-studio\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app"

timeout /t 8 /nobreak >nul
start http://127.0.0.1:8000
