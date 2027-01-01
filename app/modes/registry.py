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
        self.stt_prompt = "Извършете анализ на CV на кандидат."
        self.cv_data = CVFields()
        self.last_question = next_question(self.cv_data)

    async def process_turn(self, text: str) -> dict[str, Any]:
        current_json = self.cv_data.model_dump_json()
        prompt = f"""Ти си прецизен парсър на данни за автобиография (CV) на български език.
            Последен въпрос към кандидата: "{self.last_question}"
            Вече събрани данни до момента: {current_json}
            Нов отговор от кандидата: "{text}"
            
            Инструкции:
            1. Извлечи САМО новите или коригирани факти от новия отговор на кандидата (взимайки предвид последния въпрос).
            2. НИКОГА не попълвай мета-коментари или фрази като "Написал съм ги", "Нямам", "Не знам" като име, длъжност или образование — остави полето null или [].
            3. Ако кандидатът дава имейл и телефон заедно, раздели ги точно в email и phone.
            4. Генерирай кратко професионално обобщение (summary) на български в 2-3 изречения на база всички събрани до момента данни.
            
            Върни валиден JSON със следните ключове:
            full_name (string или null), title (string или null), email (string или null), phone (string или null), location (string или null), education (string или null), years_of_experience (int или null), projects (list of strings), skills (list of strings), languages (list of strings), summary (string или null), github (string или null), linkedin (string или null)."""
        try:
            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0.1,
            )
            data = response.choices[0].message.content
            extracted = TurnExtraction.model_validate_json(data)
            self.cv_data = merge_cv(self.cv_data, extracted)
            question = next_question(self.cv_data)
            self.last_question = question
            return {
                "data": self.cv_data.model_dump(),
                "answer": question,
            }
        except Exception as e:
            return {"error": str(e)}


class CoachMode(Mode):
    def __init__(self, client: AsyncOpenAI, model_name: str):
        super().__init__(client, model_name)
        self.stt_prompt = (
            "Техническо интервю за Junior AI / ML Engineer. Термини: LLM, VRAM, GPU, FastAPI, WebSocket, SQLite, RAG, quantization, embeddings, Python."
        )
        self.system_prompt = (
            "Ти си опитен Senior AI Engineer и интервюиращ за позиция Junior AI / ML Engineer. "
            "Водиш реалистично, но подкрепящо техническо интервю на български език (като запазваш точните английски технически термини като VRAM, KV-cache, quantization, RAG, WebSocket, latency). "
            "Задавай само по ЕДИН кратък, практически въпрос на ход (до 2 изречения), фокусиран върху реални инженерни избори (защо си избрал даден подход пред друг), без прекалено теоретизиране."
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
        self.system_prompt = (
            "Ти си асистент за синтезирано резюмиране на български език. "
            "Не преписвай всички детайли и точки от текста поред — обобщи най-важната същност "
            "и крайния извод в максимум 2 до 3 кратки, естествени изречения, подходящи за четене на глас. "
            "Не използвай Markdown символи като звездички (**), тирета или списъци."
        )

    async def process_turn(self, text: str) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": text},
        ]
        response = await self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            temperature=0.3,
        )
        summary = (response.choices[0].message.content or "").strip()
        return {"answer": summary, "data": text}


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
