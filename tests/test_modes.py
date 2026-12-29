import pytest
from app.modes.modes_registry import (
    AssistantMode,
    CoachMode,
    CVMode,
    TranscriberMode,
)
from app.modes.registry import (
    create_mode_handler,
)
from openai import AsyncOpenAI


@pytest.fixture
def mock_client():
    return AsyncOpenAI(api_key="test")


def test_create_mode_handler(mock_client):
    handler = create_mode_handler("cv", mock_client, "qwen3:14b-q8_0")
    assert isinstance(handler, CVMode)

    handler = create_mode_handler("coach", mock_client, "qwen3:14b-q8_0")
    assert isinstance(handler, CoachMode)

    handler = create_mode_handler("assistant", mock_client, "qwen3:14b-q8_0")
    assert isinstance(handler, AssistantMode)

    handler = create_mode_handler("transcriber", mock_client, "qwen3:14b-q8_0")
    assert isinstance(handler, TranscriberMode)

    with pytest.raises(ValueError):
        create_mode_handler("invalid", mock_client, "qwen3:14b-q8_0")


def test_cv_mode_reset(mock_client):
    handler = create_mode_handler("cv", mock_client, "qwen3:14b-q8_0")
    assert isinstance(handler, CVMode)
    handler.reset()
    # Проверка, че се изчисти състоянието


def test_mode_reset_base(mock_client):
    # Тестване на базовия reset метод
    handler = create_mode_handler("coach", mock_client, "qwen3:14b-q8_0")
    handler.reset()  # Трябва да не хвърля грешка
