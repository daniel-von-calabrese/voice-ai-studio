from fastapi.testclient import TestClient
from app.main import app, audio_pipeline, mode_registry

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
        # 1. Първото съобщение от сървъра винаги е "ready"
        ready_msg = ws.receive_json()
        assert ready_msg["type"] == "ready"
        assert ready_msg["mode"] == "cv"

        # 2. Изпращаме команда за прекъсване и проверяваме отговора
        ws.send_text('{"type": "interrupt"}')
        response = ws.receive_json()
        assert response["type"] == "interrupted"
