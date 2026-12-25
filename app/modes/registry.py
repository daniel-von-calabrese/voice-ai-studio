from abc import ABC, abstractmethod
from typing import Any
import json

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


# class CoachMode(Mode):
#     def __init__(self, client: AsyncOpenAI, model_name: str):
#         super().__init__(client, model_name)
#         self.stt_prompt = (
#             "Извършете анализ на разговор с коуч. Предоставете насоки и обратна връзка."
#         )
#
#     async def process_turn(self, text: str) -> dict[str, Any]:
#         prompt = f"""
#         Като коуч, анализирай текста и предостави обратна връзка:
#         {text}
#
#         Върни:
#         - Обратна връзка
#         - Предложения за подобряване
#         """
#         try:
#             response = await self.client.chat.completions.create(
#                 model=self.model_name,
#                 messages=[{"role": "user", "content": prompt}],
#                 response_format={"type": "json_object"},
#             )
#             return {"data": response.choices[0].message.content}
#         except Exception as e:
#             return {"error": str(e)}

class CoachMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = (
            "Техническо интервю за Junior AI / ML Engineer. Термини: LLM, VRAM, GPU, FastAPI, WebSocket, SQLite, RAG, quantization, embeddings, Python."
        )
        self.system_prompt = (
            "Ти си опитен Senior AI Engineer и интервюиращ за позиция Junior AI / ML Engineer. "
            "Водиш реалистично, но подкрепящо техническо интервю на български език (като запазваш точните английски технически термини като VRAM, KV-cache, quantization, RAG, WebSocket, latency). "
            "Правила:\n"
            "1. Задавай по ЕДИН конкретен въпрос на ход (започни с архитектурата на проекти с локални LLM, управление на паметта, Python/FastAPI или RAG).\n"
            "2. Когато кандидатът отговори, първо дай кратка, честна оценка (оценка от 1 до 10, какво е казал добре и какво е пропуснал), и веднага задай следващия логичен въпрос.\n"
            "3. Пиши полето 'answer' като естествена разговорна реч (без markdown звездички, таблици или булети), защото се чете на глас от синтезатор.\n"
            "4. Връщай САМО валиден JSON със следните ключове:\n"
            '{"answer": "Кратък разговорен отговор и следващ въпрос за озвучаване", '
            '"score": "Оценка на последния отговор (напр. 8/10) или Няма", '
            '"strengths": "Какво беше силно в отговора", '
            '"improvements": "Какво да се подобри на интервюто", '
            '"next_topic": "Следваща тема"}'
        )
        self.history: list[dict[str, str]] = []

    def reset(self) -> None:
        super().reset()
        self.history.clear()

    async def process_turn(self, text: str) -> dict[str, Any]:
        self.history.append({"role": "user", "content": text})
        # Пазим последните 12 съобщения, за да има контекст на интервюто
        messages = [{"role": "system", "content": self.system_prompt}] + self.history[-12:]

        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.6,
            )
            raw_content = (response.choices[0].message.content or "").strip()

            try:
                parsed = json.loads(raw_content)
            except json.JSONDecodeError:
                parsed = {"answer": raw_content}

            answer_text = str(parsed.get("answer") or raw_content).strip()
            self.history.append({"role": "assistant", "content": answer_text})

            return {
                "answer": answer_text,
                "data": parsed,
            }
        except Exception as e:
            return {
                "answer": f"Възникна грешка при връзката с модела: {e}",
                "data": {"error": str(e)},
            }


class AssistantMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = (
            "Разговор на български с личен AI асистент на технически и ежедневни теми: програмиране, хардуер, сървъри, облачни услуги, кариера."
        )
        self.system_prompt = (
            "Ти си умен, практичен и приятелски настроен личен гласов асистент. "
            "Говориш на естествен, разговорен български език като опитен колега и съветник. "
            "Правила:\n"
            "1. Отговаряй директно, ясно и по същество, без излишни клишета.\n"
            "2. Пиши отговорите като чиста реч без Markdown форматиране (без звездички **, диези #, таблици или списъци с тирета), защото текстът се чете директно на глас.\n"
            "3. Ако въпросът е практичен или технически, дай конкретна препоръка с плюсове и минуси."

            "ВАЖНО ЗА РАЗБИРАНЕТО: Входният текст идва от автоматично гласово разпознаване (STT) на потребител с леко неясна диктовка. "
            "Понякога отделни думи може да са разпознати фонетично близо, но грешно (напр. 'дъното' като 'дъхното', 'флашна' като 'плашна', 'кода' като 'хода'). "
            "Винаги възстановявай истинския смисъл по контекста на разговора и отговаряй на това, което потребителят реално има предвид, без да го поправяш или да се заяждаш за правописа. "
            "Само ако изречението е напълно неразбираемо, попитай кратко и любезно за уточнение."

        )
        self.history: list[dict[str, str]] = []

    def reset(self) -> None:
        super().reset()
        self.history.clear()

    async def process_turn(self, text: str) -> dict[str, Any]:
        self.history.append({"role": "user", "content": text})
        messages = [{"role": "system", "content": self.system_prompt}] + self.history[-14:]

        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                temperature=0.7,
            )
            answer_text = (response.choices[0].message.content or "").strip()
            self.history.append({"role": "assistant", "content": answer_text})
            return {"answer": answer_text}
        except Exception as e:
            return {
                "answer": f"Възникна грешка при връзката с модела: {e}",
                "error": str(e),
            }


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
