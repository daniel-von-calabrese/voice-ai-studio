import asyncio
import logging
import os

import edge_tts
import numpy as np

try:
    from faster_whisper import WhisperModel
    HAS_LOCAL_VAD = True
except ImportError:
    WhisperModel = None
    HAS_LOCAL_VAD = False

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

    def _transcribe_sync(self, audio: np.ndarray | str, initial_prompt: str | None = None) -> str:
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
