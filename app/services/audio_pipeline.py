import asyncio
import base64
import io
import logging
import os
import subprocess
import wave

import edge_tts
import numpy as np
from openai import OpenAI

try:
    from faster_whisper import WhisperModel
    LOCAL_VOICE = True
except ImportError:
    WhisperModel = None
    LOCAL_VOICE = False

log = logging.getLogger("voice-studio.audio")


class AudioPipeline:
    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        compute_type: str | None = None,
        tts_voice: str | None = None,
    ):
        self.model_name = model_name or os.getenv("WHISPER_MODEL", "deepdml/faster-whisper-large-v3-turbo-ct2")
        self.device = device or os.getenv("WHISPER_DEVICE", "cuda")
        self.compute_type = compute_type or os.getenv("WHISPER_COMPUTE_TYPE", "float16")
        self.tts_voice = tts_voice or os.getenv("TTS_VOICE", "bg-BG-BorislavNeural")
        self.whisper: WhisperModel | None = None
        self.local_files_only = True
        self._stt_lock = asyncio.Lock()

    async def load(self) -> None:
        if WhisperModel is None:
            log.info("Няма faster-whisper: транскрипцията минава през Gemini.")
            return
        log.info(
            "Load Whisper model: %s (%s / %s)",
            self.model_name,
            self.device,
            self.compute_type,
        )
        self.whisper = await asyncio.to_thread(
            WhisperModel,
            self.model_name,
            device=self.device,
            compute_type=self.compute_type,
            local_files_only=self.local_files_only,
        )
        log.info("Whisper моделът е зареден успешно.")

    def _transcribe_cloud(self, audio: np.ndarray | str) -> str:
        if isinstance(audio, str):  # качен файл -> 16 kHz mono WAV
            wav = subprocess.run(
                ["ffmpeg", "-i", audio, "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
                capture_output=True, check=True,
            ).stdout
        else:  # float32 16 kHz от микрофона
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
            wav = buf.getvalue()

        client = OpenAI(
            api_key=os.getenv("LLM_API_KEY"),
            base_url=os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
            timeout=90,
        )
        response = client.chat.completions.create(
            model=os.getenv("LLM_MODEL", "gemini-2.5-flash-lite"),
            messages=[{"role": "user", "content": [
                {"type": "text", "text": "Transcribe this audio verbatim (usually Bulgarian). "
                                         "Return only the transcript, or nothing if there is no speech."},
                {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}},
            ]}],
        )
        return (response.choices[0].message.content or "").strip()

    def _transcribe_sync(self, audio: np.ndarray | str, initial_prompt: str | None = None) -> str:
        if WhisperModel is None:
            return self._transcribe_cloud(audio)
        if self.whisper is None:
            raise RuntimeError("Whisper моделът не е инициализиран.")
        segments, _ = self.whisper.transcribe(
            audio,
            beam_size=8,
            vad_filter=True,
            condition_on_previous_text=False,
            language="bg",
            initial_prompt=(
                "Разговор на български език с личен AI асистент. "
                "Често използвани думи и термини: дънна платка, кондензатор, BIOS, програматор, "
                "видеокарта, Tesla V100, VRAM, Python, FastAPI, GitHub, интервю, сървър, "
                "домейн, база данни, SQLite, микрофон, снимка, LLaVA, Qwen."
            ),
        )
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(
        self, audio: np.ndarray | str, initial_prompt: str | None = None
    ) -> str:
        try:
            async with self._stt_lock:
                return await asyncio.to_thread(self._transcribe_sync, audio, initial_prompt)
        except Exception as e:
            log.error(f"Грешка при транскрипция: {e}")
            raise  # or return empty str

    async def synthesize(self, text: str) -> bytes:
        if not text.strip():
            return b""
        try:
            chunks: list[bytes] = []
            async for item in edge_tts.Communicate(text, self.tts_voice).stream():
                if item["type"] == "audio":
                    chunks.append(item["data"])
            return b"".join(chunks)
        except Exception as e:
            log.error(f"Грешка при синтез на глас: {e}")
            return b""
