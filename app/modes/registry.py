from abc import ABC, abstractmethod
from typing import Any

from .cv_logic import CVFields, TurnExtraction, merge_cv, next_question
from openai import AsyncOpenAI


class Mode(ABC):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        self.client = client
        self.model_name = model_name
        self.stt_prompt = ""
        self.speak_reply = True

    @abstractmethod
    async def process_turn(self, text: str) -> dict[str, Any]:
        pass

    def reset(self):
        pass


class CVMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = "Извършете анализ на CV на кандидат. Извличайте име, години опит, умения, езици и обобщение."
        self.cv_data = CVFields()

    async def process_turn(self, text: str) -> dict[str, Any]:
        # Примерен prompt за LLM
        prompt = f"""
        Анализирай текста и извлечи информация за CV:
        {text}

        Използвай следната структура:
        - Име и фамилия
        - Години опит
        - Умения
        - Езици
        - Обобщение

        Върни JSON с полета: full_name, years_of_experience, skills, languages, summary
        """
        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
            data = response.choices[0].message.content
            extracted = TurnExtraction.model_validate_json(data)
            self.cv_data = merge_cv(self.cv_data, extracted)
            return {
                "data": self.cv_data.model_dump(),
                "answer": next_question(self.cv_data),
            }
        except Exception as e:
            return {"error": str(e)}


class CoachMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = (
            "Извършете анализ на разговор с коуч. Предоставете насоки и обратна връзка."
        )

    async def process_turn(self, text: str) -> dict[str, Any]:
        prompt = f"""
        Като коуч, анализирай текста и предостави обратна връзка:
        {text}

        Върни:
        - Обратна връзка
        - Предложения за подобряване
        """
        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
            return {"data": response.choices[0].message.content}
        except Exception as e:
            return {"error": str(e)}


class AssistantMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = (
            "Извършете анализ на разговор с асистент. Отговорете на въпросите."
        )

    async def process_turn(self, text: str) -> dict[str, Any]:
        prompt = f"""
        Отговори на въпроса:
        {text}
        """
        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
            )
            return {"answer": response.choices[0].message.content}
        except Exception as e:
            return {"error": str(e)}


class TranscriberMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = "Извършете транскрипция на разговор."

    async def process_turn(self, text: str) -> dict[str, Any]:
        return {"data": text}


# Регистър на режимите
MODES: dict[str, type] = {
    "cv": CVMode,
    "coach": CoachMode,
    "assistant": AssistantMode,
    "transcriber": TranscriberMode,
}


def create_mode_handler(mode: str, client: AsyncOpenAI, model_name: str) -> Mode:
    mode_class = MODES.get(mode)
    if not mode_class:
        raise ValueError(f"Непознат режим: {mode}")
    return mode_class(client, model_name)
