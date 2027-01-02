> **Live Cloud Demo (Google Cloud Run):** https://voice-ai-studio-1000481226665.europe-west1.run.app/  
> *(Note: Cloud instance runs on CPU/RAM with Gemini Flash Lite API fallback; local benchmark metrics below were measured on NVIDIA Tesla V100 32GB).*

https://github.com/user-attachments/assets/dcdfe284-d2cc-4203-bf68-277fbc524d29

# Voice AI Studio (v5)

A low-latency multimodal voice and text AI studio with local inference (STT, Vision/OCR, LLM) and neural Bulgarian TTS.

## Key Features

* **Hybrid low-latency pipeline (STT → LLM → TTS):** Local Silero VAD, Whisper, Tesseract OCR/LLaVA, and \llama-server`, paired with lightweight neural TTS (`edge-tts`) for natural Bulgarian speech.`

* **Multimodal and text interface:**

  * Real-time voice communication over WebSockets.

  * Text input with `Enter` to send.

  * Multiple images per prompt from file, mobile camera or `Ctrl+V`, previewed and sent together with the question.

  * Tesseract OCR (`eng+bul`) for screenshots with text, LLaVA for images without text.

* **Conversation modes:** CV builder (default), interview coach, voice assistant and transcription with summary.

  * Conversation memory with instant context reset.

  * Prompts tuned for speech synthesis and tolerant of STT noise.

  * Extracted CV data can be downloaded as JSON.

* **VRAM management:**

  * The LLaVA vision model is lazy-loaded on demand.

  * `q8_0` KV-cache quantization, about 18 GB VRAM for the LLM (tested on Tesla V100).

* **Observability and performance:**

  * Voice, text and image turns are logged to SQLite (WAL mode).

  * Latency telemetry (`stt_ms`, `llm_ms`, `tts_ms`) and SHA-256 vision response caching.

***

## Architecture & Tech Stack

```mermaid
flowchart LR
    UI["Browser (HTML / CSS / JS)"]
    API["FastAPI :8000"]
    UI <-->|"WebSocket /ws/voice"| API
    UI -->|"POST /analyze-image"| API
    API --> STT["Silero VAD + Whisper"]
    API --> LLM["llama-server :8080"]
    API --> VIS["Tesseract OCR / LLaVA"]
    API --> TTS["TTS (Bulgarian, online)"]
    API --> DB[("SQLite")]
```

* **Backend:** Python, FastAPI, WebSockets, `asyncio`

* **Inference:** `llama.cpp` (`llama-server`), LLaVA for vision

* **Testing:** `pytest` (`tests/test_e2e.py`)

***

## Quick Start (Windows)

### Requirements

Python virtual environment in `.venv`, a CUDA build of `llama.cpp`, and Tesseract OCR with `bul.traineddata`:

```powershell
winget install UB-Mannheim.TesseractOCR
.venv\Scripts\python.exe -m pip install pytesseract
```

Adjust the model, project and `HF_HOME` paths in `start.bat`. Hugging Face models must be downloaded in advance (`HF_HUB_OFFLINE=1`).

### 1. Start

```bat
start.bat
```

Starts `llama-server` and the web app, then opens `http://127.0.0.1:8000`.

### 2. Stop and free VRAM

```bat
stop.bat
```

Stops both processes and prints current GPU memory usage.

### 3. Run tests

```powershell
pytest
```

***

## ⚡ Local Inference Benchmarks

Custom CUDA/cuBLAS build of `llama.cpp` (`build 11138`) with full GPU offloading (`-ngl 99`), Flash Attention (`-fa 1`) and tuned batching (`-b 4096 -ub 2048`).

* **GPU:** NVIDIA Tesla V100 PCIe 32GB HBM2 (Volta, `sm_70`)

* **CPU / RAM:** AMD Ryzen 5 5600 (6C/12T @ 4.64 GHz) • 32GB DDR4-3200

* **Primary LLM:** `Qwen3-Coder-30B-A3B` (MoE, 30.53B total / 3.3B active parameters, `Q4_K_M`, 17.28 GiB)

| Workload                        | Test Configuration                  |  Throughput (`t/s`)  |          Latency          |
| :------------------------------ | :---------------------------------- | :------------------: | :-----------------------: |
| **Prompt processing (prefill)** | `pp2048` (`-b 4096 -ub 2048 -fa 1`) | **1,920.05 ± 11.43** | \~1.07 s for 2,048 tokens |
| **Token generation (decode)**   | `tg128` (`-b 4096 -ub 2048 -fa 1`)  |   **140.21 ± 0.67**  |  \~0.91 s for 128 tokens  |

## Known Limitations

* OCR can misread characters, especially zeros in console fonts and long IDs.

* The server listens on `127.0.0.1` only.

* Speech synthesis (\edge-tts`) requires an active internet connection; all ASR, Vision/OCR, and LLM inference run 100% locally.`
