import asyncio
import base64
import traceback
import gc
import hashlib
import json
import logging
import os
import tempfile
import time
from builtins import print
from collections import OrderedDict
import uuid
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Annotated
import threading
import webbrowser

import pytesseract
from PIL import Image, ImageOps

try:
    import torch
    from silero_vad import load_silero_vad
    from faster_whisper import WhisperModel
    from transformers import AutoProcessor, BitsAndBytesConfig, LlavaForConditionalGeneration
except ImportError:
    torch = None
    load_silero_vad = None
    WhisperModel = None
    AutoProcessor = None
    BitsAndBytesConfig = None
    LlavaForConditionalGeneration = None

import httpx
import numpy as np
from fastapi import (
    FastAPI,
    File,
    Form,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    HTTPException,
    Response,
)
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openai import AsyncOpenAI
from pydantic import ValidationError
from app.services.audio_pipeline import AudioPipeline
from app.modes.modes_registry import ModeRegistry
from io import BytesIO

from app.db import (
    add_turn,
    find_cached_vision_in_db,
    get_or_create_conversation,
    get_recent_turns,
    update_conversation_mode,
    Turn,
)

LOCAL_VOICE = None not in (torch, load_silero_vad, WhisperModel)
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or os.getenv("OLLAMA_BASE_URL") or (
    "http://127.0.0.1:8080/v1/" if LOCAL_VOICE else "https://generativelanguage.googleapis.com/v1beta/openai/")).strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", "not-needed")
LLM_MODEL = os.getenv("LLM_MODEL") or os.getenv("OLLAMA_MODEL") or ("qwen3-coder-30b" if LOCAL_VOICE else "gemini-2.5-flash-lite")
VAD_RMS = float(os.getenv("VAD_RMS", "0.015"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("voice-studio")

RATE = 16000
FRAME = 512
MAX_SECONDS = 22
MODEL_ID = "llava-hf/llava-1.5-7b-hf"

# --- Config LLaVA VRAM and cache ---
LLAVA_IDLE_TIMEOUT = 300
VISION_CACHE_MAX_SIZE = 50

ml_models: dict = {}
llava_lock = asyncio.Lock()
last_llava_used: float = 0.0
vision_cache: OrderedDict[str, str] = OrderedDict()

mode_registry = ModeRegistry()
audio_pipeline = AudioPipeline()
llm_client = AsyncOpenAI(
    base_url=LLM_BASE_URL,
    api_key=LLM_API_KEY,
    timeout=90,
)


if os.name == "nt":
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def run_ocr(image_bytes: bytes) -> str:
    img = Image.open(BytesIO(image_bytes)).convert("L")
    if np.asarray(img).mean() < 128:      # тъмна конзола -> черен текст на бял фон
        img = ImageOps.invert(img)
    img = img.resize((img.width * 3, img.height * 3), Image.LANCZOS)
    return pytesseract.image_to_string(
        img, lang="eng+bul", config="--psm 6 -c preserve_interword_spaces=1"
    ).strip()


async def unload_llava_model() -> bool:
    """Безопасно премахва LLaVA от RAM и освобождава VRAM на Tesla V100."""
    global last_llava_used
    async with llava_lock:
        if "llava_model" not in ml_models and "llava_processor" not in ml_models:
            return False
        ml_models.pop("llava_model", None)
        ml_models.pop("llava_processor", None)
        last_llava_used = 0.0
        gc.collect()
        if torch and torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
        print("[VRAM] LLaVA е разтоварена. Освободени са ~8 GB VRAM.")
        return True


async def wait_for_llama_server(
    base_url: str = "http://127.0.0.1:8080",
    timeout_seconds: float = 60.0,
    poll_interval: float = 1.0,
) -> None:
    """Изчаква llama-server да зареди Qwen3-14B напълно във VRAM."""
    health_url = f"{base_url.rstrip('/')}/health"
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds

    print(f"Изчакване на llama-server ({health_url}) да зареди модела...")
    async with httpx.AsyncClient(timeout=2.0) as client:
        while loop.time() < deadline:
            try:
                resp = await client.get(health_url)
                if resp.status_code == 200:
                    print("llama-server е готов и Qwen3-14B е зареден във VRAM.")
                    return
            except httpx.RequestError:
                pass
            await asyncio.sleep(poll_interval)

    raise TimeoutError(f"llama-server не отговори с 200 OK в рамките на {timeout_seconds} сек.")


async def llava_idle_watchdog():
    """Фонова задача, която проверява на всеки 30 сек. дали LLaVA е неактивна."""
    while True:
        await asyncio.sleep(30)
        if ml_models and last_llava_used > 0:
            idle_time = time.monotonic() - last_llava_used
            if idle_time >= LLAVA_IDLE_TIMEOUT:
                print(f"[VRAM] LLaVA е неактивна от {int(idle_time)} сек. Стартиране на разтоварване...")
                await unload_llava_model()


# Automatic start-up model handler
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Wait for llama-server to load the model before VRAM check
    llama_base = LLM_BASE_URL.rstrip("/").removesuffix("/v1")
    if LOCAL_VOICE:
        await wait_for_llama_server(base_url=llama_base, timeout_seconds=60.0)

    # 2. Loads Whisper first
    await audio_pipeline.load()
    print("Whisper model is loaded.")

    # 3. Open the browser once per start.bat run (not on every --reload)
    if LOCAL_VOICE and not BROWSER_FLAG.exists():
        BROWSER_FLAG.touch()
        threading.Timer(0.6, webbrowser.open, args=(APP_URL,)).start()

    yield

    # 4. Clears and stop the server
    print("Stop server and unloads resources...")
    await llm_client.close()
    ml_models.clear()
    if torch and torch.cuda.is_available():
        torch.cuda.empty_cache()


async def get_llava():
    global last_llava_used
    last_llava_used = time.monotonic()

    if "llava_model" in ml_models and "llava_processor" in ml_models:
        return ml_models["llava_processor"], ml_models["llava_model"]

    async with llava_lock:
        if "llava_model" in ml_models and "llava_processor" in ml_models:
            return ml_models["llava_processor"], ml_models["llava_model"]

        try:
            ml_models["llava_processor"] = AutoProcessor.from_pretrained("llava-hf/llava-1.5-7b-hf")
            ml_models["llava_model"] = LlavaForConditionalGeneration.from_pretrained(
                "llava-hf/llava-1.5-7b-hf",
                quantization_config=BitsAndBytesConfig(load_in_8bit=True),
                device_map="auto",
            )
            last_llava_used = time.monotonic()
            return ml_models["llava_processor"], ml_models["llava_model"]
        except Exception:
            ml_models.pop("llava_model", None)
            ml_models.pop("llava_processor", None)
            gc.collect()
            if torch and torch.cuda.is_available():
                torch.cuda.empty_cache()
            raise


APP_URL = "http://127.0.0.1:8000"
BROWSER_FLAG = Path(tempfile.gettempdir()) / "voiceai_browser.flag"

BASE_DIR = Path(__file__).resolve().parents[1]
app = FastAPI(title="Voice AI Studio", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/")
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/api/history/{conversation_id}")
async def get_history(conversation_id: str):
    turns = await load_conversation_history(conversation_id)

    return {
        "conversation_id": conversation_id,
        "turns": [
            {
                "user_text": turn.user_text,
                "assistant_text": turn.assistant_text
            }
            for turn in turns
        ]
    }


async def load_conversation_history(conversation_id):
    try:
        history = await asyncio.to_thread(get_recent_turns, conversation_id, 20)
        return history
    except Exception:
        return PlainTextResponse(traceback.format_exc(), status_code=500)


@app.post("/api/transcribe-file")
async def transcribe_file(file: UploadFile = File(...)):
    """Endpoint for audio file uploading (mp3/wav) -> transcript + summary."""
    suffix = os.path.splitext(file.filename or "audio.mp3")[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    try:
        t0 = time.perf_counter()
        transcript = await audio_pipeline.transcribe(tmp_path)
        stt_ms = round((time.perf_counter() - t0) * 1000, 1)

        handler = mode_registry.create_handler("transcriber", llm_client, LLM_MODEL)
        t1 = time.perf_counter()
        result = await handler.process_turn(transcript)
        llm_ms = round((time.perf_counter() - t1) * 1000, 1)

        return {
            "filename": file.filename,
            "transcript": transcript,
            "summary": result.get("data"),
            "metrics": {"stt_ms": stt_ms, "llm_ms": llm_ms},
        }
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.websocket("/ws/voice")
async def voice_ws(
    websocket: WebSocket,
    mode: str = Query(default="cv", pattern="^(cv|coach|assistant|transcriber)$"),
):
    await websocket.accept()
    session_id = str(uuid.uuid4())
    conversation_id = websocket.query_params.get("cid") or str(uuid.uuid4())
    handler = mode_registry.create_handler(mode, llm_client, LLM_MODEL)

    await asyncio.to_thread(get_or_create_conversation, conversation_id, mode)

    detector = None
    if LOCAL_VOICE:
        detector = await asyncio.to_thread(load_silero_vad, onnx=True)
        detector.reset_states()

    send_lock = asyncio.Lock()
    task: asyncio.Task | None = None
    utterance: list[np.ndarray] = []
    carry = np.zeros(0, dtype=np.float32)
    has_speech = False
    silent_frames = 0
    speech_frames = 0
    generation = 0

    async def send_json(data: dict):
        async with send_lock:
            await websocket.send_json(data)

    async def process_utterance(audio: np.ndarray, ticket: int):
        metrics = {}
        try:
            t0 = time.perf_counter()
            text = await audio_pipeline.transcribe(audio, initial_prompt=handler.stt_prompt)
            metrics["stt_ms"] = round((time.perf_counter() - t0) * 1000, 1)

            if ticket != generation or not text:
                return
            await send_json({"type": "transcript", "text": text})

            t1 = time.perf_counter()
            result = await handler.process_turn(text)
            metrics["llm_ms"] = round((time.perf_counter() - t1) * 1000, 1)

            if ticket != generation:
                return

            reply_text = result.get("answer", "")
            await send_json(
                {
                    "type": "state",
                    "mode": mode,
                    "data": result.get("data", {}),
                    "answer": reply_text,
                }
            )

            if reply_text and handler.speak_reply:
                t2 = time.perf_counter()
                mp3 = await audio_pipeline.synthesize(reply_text)
                metrics["tts_ms"] = round((time.perf_counter() - t2) * 1000, 1)

                if ticket != generation:
                    return

                await send_json({"type": "metrics", **metrics})
                if mp3:
                    async with send_lock:
                        await websocket.send_json(
                            {"type": "audio", "mime": "audio/mpeg"}
                        )
                        await websocket.send_bytes(mp3)
            else:
                metrics["tts_ms"] = 0.0
                await send_json({"type": "metrics", **metrics})

            await asyncio.to_thread(
                add_turn,
                conversation_id,
                text,
                reply_text,
                mode=mode,
                stt_ms=metrics.get("stt_ms", 0.0),
                llm_ms=metrics.get("llm_ms", 0.0),
                tts_ms=metrics.get("tts_ms", 0.0),
            )

        except asyncio.CancelledError:
            raise
        except (ValidationError, Exception) as exc:
            log.exception("Грешка при обработка в режим %s", mode)
            if ticket == generation:
                await send_json({"type": "error", "message": str(exc)[:180]})

    async def process_image_context(description: str, ticket: int, thumb: str | None = None, question: str = ""):
        metrics = {}
        try:
            task_text = (
                f"Отговори на въпроса: {question}" if question
                else "Коментирай накратко какво виждаш и попитай как можеш да помогнеш."
            )
            prompt_for_llm = (
                f"[Потребителят качи изображение. Извлечено от визуалния модул:\n{description}]\n"
                f"{task_text}\nОтговаряй на български."
            )
            t1 = time.perf_counter()
            result = await handler.process_turn(prompt_for_llm)
            metrics["llm_ms"] = round((time.perf_counter() - t1) * 1000, 1)

            if ticket != generation:
                return

            reply_text = result.get("answer", "")
            await send_json(
                {
                    "type": "state",
                    "mode": mode,
                    "data": result.get("data", {}),
                    "answer": reply_text,
                }
            )

            if reply_text and handler.speak_reply:
                t2 = time.perf_counter()
                mp3 = await audio_pipeline.synthesize(reply_text)
                metrics["tts_ms"] = round((time.perf_counter() - t2) * 1000, 1)

                if ticket != generation:
                    return

                metrics["stt_ms"] = 0.0
                await send_json({"type": "metrics", **metrics})
                if mp3:
                    async with send_lock:
                        await websocket.send_json(
                            {"type": "audio", "mime": "audio/mpeg"}
                        )
                        await websocket.send_bytes(mp3)
            else:
                metrics["stt_ms"] = 0.0
                metrics["tts_ms"] = 0.0
                await send_json({"type": "metrics", **metrics})

            user_display = thumb if (thumb or "").startswith("data:image/") else "[Изображение]"
            if question:
                user_display += f"|||{question}"

            await asyncio.to_thread(
                add_turn,
                conversation_id,
                user_display,
                reply_text,
                mode=mode,
                image_description=description,
                llm_ms=metrics.get("llm_ms", 0.0),
                tts_ms=metrics.get("tts_ms", 0.0),
            )

        except asyncio.CancelledError:
            raise
        except (ValidationError, Exception) as exc:
            log.exception("Грешка при обработка на изображение в режим %s", mode)
            if ticket == generation:
                await send_json({"type": "error", "message": str(exc)[:180]})

    await send_json({"type": "ready", "session_id": session_id, "mode": mode, "sample_rate": RATE})

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            if message.get("text"):
                try:
                    cmd = json.loads(message["text"])
                except json.JSONDecodeError:
                    continue

                cmd_type = cmd.get("type")
                if cmd_type == "interrupt":
                    generation += 1
                    if task and not task.done():
                        task.cancel()
                    await send_json({"type": "interrupted"})
                elif cmd_type == "reset":
                    generation += 1
                    if task and not task.done():
                        task.cancel()
                    handler.reset()
                    await send_json({"type": "reset_done", "mode": mode})
                elif cmd_type == "image_context":
                    desc = (cmd.get("description") or "").strip()
                    thumb = cmd.get("thumbnail")
                    question = (cmd.get("question") or "").strip()
                    if desc:
                        generation += 1
                        if task and not task.done():
                            task.cancel()
                        ticket = generation
                        await send_json({"type": "processing"})
                        task = asyncio.create_task(process_image_context(desc, ticket, thumb=thumb, question=question))
                elif cmd_type == "text_message":
                    user_msg = (cmd.get("text") or "").strip()
                    if user_msg:
                        generation += 1
                        if task and not task.done():
                            task.cancel()
                        ticket = generation
                        await send_json({"type": "processing"})

                        async def process_text_turn(msg: str, t_id: int):
                            t1 = time.perf_counter()
                            res = await handler.process_turn(msg)
                            llm_ms = round((time.perf_counter() - t1) * 1000, 1)
                            if t_id != generation:
                                return
                            reply = res.get("answer", "")
                            await send_json(
                                {"type": "state", "mode": mode, "data": res.get("data", {}), "answer": reply})
                            if reply and handler.speak_reply:
                                t2 = time.perf_counter()
                                mp3 = await audio_pipeline.synthesize(reply)
                                tts_ms = round((time.perf_counter() - t2) * 1000, 1)
                                await send_json({"type": "metrics", "stt_ms": 0.0, "llm_ms": llm_ms, "tts_ms": tts_ms})
                                if mp3:
                                    async with send_lock:
                                        await websocket.send_json({"type": "audio", "mime": "audio/mpeg"})
                                        await websocket.send_bytes(mp3)
                            await asyncio.to_thread(add_turn, conversation_id, msg, reply, mode=mode, llm_ms=llm_ms)

                        task = asyncio.create_task(process_text_turn(user_msg, ticket))

                continue

            payload = message.get("bytes")
            if not payload or len(payload) % 2:
                continue

            pcm = np.frombuffer(payload, dtype="<i2").astype(np.float32) / 32768.0
            carry = np.concatenate((carry, pcm))

            while len(carry) >= FRAME:
                frame = carry[:FRAME].copy()
                carry = carry[FRAME:]
                if detector:
                    voiced = float(detector(torch.from_numpy(frame), RATE).item()) >= 0.5
                else:
                    voiced = float(np.sqrt(np.mean(frame ** 2))) >= VAD_RMS

                if voiced:
                    if not has_speech:
                        has_speech = True
                        generation += 1
                        if task and not task.done():
                            task.cancel()
                        await send_json({"type": "speech_start"})
                    silent_frames = 0
                    speech_frames += 1
                elif has_speech:
                    silent_frames += 1

                if has_speech:
                    utterance.append(frame)

                if has_speech and (
                    silent_frames >= 60 or len(utterance) * FRAME >= RATE * MAX_SECONDS
                ):
                    valid = speech_frames >= 6
                    audio = (
                        np.concatenate(utterance)
                        if utterance
                        else np.empty(0, dtype=np.float32)
                    )
                    utterance = []
                    has_speech = False
                    silent_frames = 0
                    speech_frames = 0
                    if detector:
                        detector.reset_states()
                    if valid:
                        ticket = generation
                        await send_json({"type": "processing"})
                        task = asyncio.create_task(process_utterance(audio, ticket))

    except WebSocketDisconnect:
        log.info("The Client has been disconnected: session=%s", session_id)
    finally:
        if task and not task.done():
            task.cancel()


@app.post("/analyze-image")
async def analyze_image(
    image: UploadFile = File(...),
    prompt: Annotated[str, Form()] = "Transcribe all visible text verbatim, line by line, including column headers "
                                        "and every number. Keep table rows together. Do not summarize or guess. "
                                        "Cyrillic text is Bulgarian. If there is no text, describe the image.",
    max_new_tokens: Annotated[int, Form()] = 768,
):
    image_bytes = await image.read()
    # Комбинираме хеша на файла + prompt-а, за да може същата снимка да се пита с различни въпроси
    cache_key = hashlib.sha256(image_bytes + prompt.encode("utf-8")).hexdigest()

    if cache_key in vision_cache:
        vision_cache.move_to_end(cache_key)
        return {"description": vision_cache[cache_key], "cached": True}

    try:
        ocr_text = await asyncio.to_thread(run_ocr, image_bytes)
    except Exception:
        log.exception("OCR грешка")
        ocr_text = ""

    if sum(c.isalnum() for c in ocr_text) >= 40:
        vision_cache[cache_key] = ocr_text
        if len(vision_cache) > VISION_CACHE_MAX_SIZE:
            vision_cache.popitem(last=False)
        return {"description": ocr_text, "cached": False}

    if not LOCAL_VOICE:
        url = f"data:{image.content_type or 'image/png'};base64,{base64.b64encode(image_bytes).decode()}"
        response = await llm_client.chat.completions.create(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": url}},
            ]}],
        )
        return {"description": (response.choices[0].message.content or "").strip(), "cached": False}

    processor, model = await get_llava()

    try:
        pil_image = Image.open(BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {exc}") from exc

    clean_prompt = str(prompt) if isinstance(prompt, str) else "Describe this image in detail."
    clean_tokens = int(max_new_tokens) if isinstance(max_new_tokens, int) else 200

    def _run_llava() -> str:
        formatted_prompt = f"USER: <image>\n{clean_prompt}\nASSISTANT:"
        inputs = processor(
            images=pil_image,
            text=formatted_prompt,
            return_tensors="pt",
        ).to("cuda")

        if "pixel_values" in inputs:
            inputs["pixel_values"] = inputs["pixel_values"].to(torch.float16)

        with torch.inference_mode():
            output_ids = model.generate(
                **inputs,
                max_new_tokens=clean_tokens,
                do_sample=False,
            )

        input_length = inputs["input_ids"].shape[1]
        return processor.decode(output_ids[0][input_length:], skip_special_tokens=True).strip()

    description = await asyncio.to_thread(_run_llava)

    # Write in LRU cache
    vision_cache[cache_key] = description
    if len(vision_cache) > VISION_CACHE_MAX_SIZE:
        vision_cache.popitem(last=False)

    global last_llava_used
    last_llava_used = time.monotonic()
    return {"description": description, "cached": False}


@app.post("/unload-vision")
async def manual_unload_vision():
    """Позволява ръчно освобождаване на VRAM от интерфейса или API."""
    unloaded = await unload_llava_model()
    return {"unloaded": unloaded}


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt(response: Response):
    content = (
        "User-agent: LinkedInBot\n"
        "Allow: /\n\n"
        "User-agent: *\n"
        "Disallow: /\n"
    )
    return PlainTextResponse(content=content, headers={"X-Robots-Tag": "noarchive"})
