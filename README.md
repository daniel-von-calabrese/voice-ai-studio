# Voice AI Studio (Tesla V100 Optimized)

## Structure
- `src/voice_ai_studio/` - main code
- `static/` - CSS, JS
- `templates/` - HTML templates
- `tests/` - tests

## Architecture
- **Backend**: FastAPI with Ollama integration (qwen3:30b:A3b) and `faster-whisper`.
- **Audio processing**: CUDA float16 for performance optimization.
- **Database**: SQLite for session and metrics logging.
- **GPU**: Tesla V100 (32GB VRAM).

## Benchmarks
- **Tesla V100 (32GB VRAM)**:
  - `faster-whisper` (large-v3-turbo-ct2): ~0.8s for transcription.
  - `qwen3:14b`: ~1.2s for response generation.
- **GTX 1050 Ti**:
  - `faster-whisper`: ~2.5s.
  - `qwen3:14b`: ~3.8s.

## Install and run
1. Install dependencies:
   ```
   uv add fastapi uvicorn faster-whisper edge-tts ...
2. Run: `run.bat`
3. Open: `http://127.0.0.1:8000`
