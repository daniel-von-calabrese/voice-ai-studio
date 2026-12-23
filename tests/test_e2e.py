import io
import sqlite3
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app, audio_pipeline, mode_registry
from PIL import Image

from app.main import app

client = TestClient(app)


def test_transcribe_file(monkeypatch):
    async def fake_transcribe(audio, initial_prompt=None):
        return "Тестова транскрипция"

    class FakeHandler:
        async def process_turn(self, text):
            return {"data": {"summary": "Кратко резюме"}, "answer": ""}

    monkeypatch.setattr(audio_pipeline, "transcribe", fake_transcribe)
    monkeypatch.setattr(
        mode_registry, "create_handler", lambda *args, **kwargs: FakeHandler()
    )

    response = client.post(
        "/api/transcribe-file",
        files={"file": ("test.mp3", b"fake audio data", "audio/mpeg")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "Тестова транскрипция"
    assert body["summary"] == {"summary": "Кратко резюме"}


def test_websocket_mode():
    with client.websocket_connect("/ws/voice?mode=cv") as ws:
        history_msg = ws.receive_json()
        assert history_msg["type"] == "history"

        # 1. Първото съобщение от сървъра винаги е "ready"
        ready_msg = ws.receive_json()
        assert ready_msg["type"] == "ready"
        assert ready_msg["mode"] == "cv"

        # 2. Изпращаме команда за прекъсване и проверяваме отговора
        ws.send_text('{"type": "interrupt"}')
        response = ws.receive_json()
        assert response["type"] == "interrupted"


def _create_dummy_png() -> bytes:
    """Създава минимално валидно PNG изображение в паметта."""
    img = Image.new("RGB", (64, 64), color=(20, 40, 80))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_sqlite_wal_and_tables():
    """Проверява дали базата работи в WAL режим и има нужните таблици."""
    conn = sqlite3.connect("voice_sessions.db")
    journal = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
    conn.close()

    assert journal.lower() == "wal"
    assert len(tables) >= 2


# @patch("app.main.analyze_image", return_value="Тестово описание на дънна платка с PCIe слотове.")
# def test_analyze_image(mock_llava):
def test_analyze_image():
    """Тества /analyze-image, инференцията с мокнат LLaVA и повторния отговор от RAM кеша."""
    from unittest.mock import AsyncMock, MagicMock, patch
    import torch
    from app.main import vision_cache

    vision_cache.clear()

    # Минимални mock обекти за processor и model
    fake_inputs = MagicMock()
    fake_inputs.to.return_value = {"input_ids": torch.zeros((1, 5), dtype=torch.long)}

    fake_processor = MagicMock(return_value=fake_inputs)
    fake_processor.decode.return_value = "Тестово описание на дънна платка с PCIe слотове."

    fake_model = MagicMock()
    fake_model.generate.return_value = torch.zeros((1, 10), dtype=torch.long)

    with patch("app.main.get_llava", new=AsyncMock(return_value=(fake_processor, fake_model))) as mock_get_llava:
        png_bytes = _create_dummy_png()
        data = {"prompt": "Опиши компонентите"}

        # 1. Първа заявка -> минава през мокнатия LLaVA
        resp1 = client.post(
            "/analyze-image",
            files={"image": ("boardview.png", png_bytes, "image/png")},
            data=data,
        )
        assert resp1.status_code == 200
        body1 = resp1.json()
        assert body1["cached"] is False
        assert "PCIe" in body1["description"]
        assert mock_get_llava.call_count == 1

        # 2. Втора идентична заявка -> трябва да дойде директно от vision_cache
        resp2 = client.post(
            "/analyze-image",
            files={"image": ("boardview.png", png_bytes, "image/png")},
            data=data,
        )
        assert resp2.status_code == 200
        body2 = resp2.json()
        assert body2["cached"] is True
        assert body2["description"] == body1["description"]
        assert mock_get_llava.call_count == 1