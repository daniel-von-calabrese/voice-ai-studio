from typing import Any

from pydantic import BaseModel, Field, field_validator


class CVFields(BaseModel):
    # model_config = ConfigDict(extra="forbid")
    full_name: str | None = None
    title: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    education: str | None = None
    years_of_experience: int | None = None
    projects: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    summary: str | None = None
    github: str | None = None
    linkedin: str | None = None

    @field_validator("languages", "skills", "projects", mode="before")
    @classmethod
    def coerce_to_string_list(cls, value: Any) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if isinstance(value, list):
            result = []

            for item in value:
                if isinstance(item, str) and item.strip():
                    result.append(item.strip())
                elif isinstance(item, dict):
                    parts = [str(v).strip() for v in item.values() if v]
                    if parts:
                        result.append(" - ".join(parts))
            return result
        return []


class TurnExtraction(CVFields):
    assistant_reply: str = Field(
        default="Разкажете ми повече за вашия опит и умения.",
        description=(
            "Естествен, кратък отговор или следващ въпрос на български език (1–2 изречения), "
            "с който събираш липсващите данни от профила: име, желана длъжност/позиция, "
            "контакти (имейл, телефон, град), години опит, технически умения, предишен трудов стаж,"
            "образование, ключови проекти и владеене на езици. Питай само за едно-две неща на ход."
        ),
    )


def merge_cv(old: CVFields, new: CVFields) -> CVFields:
    data = old.model_dump()
    updated = new.model_dump()
    for field in ("full_name", "years_of_experience", "summary", "title", "email", "phone", "location", "education", "github", "linkedin"):
        if updated[field] is not None and (
            not isinstance(updated[field], str) or updated[field].strip()
        ):
            data[field] = updated[field]
    for field in ("skills", "languages", "projects"):
        combined = data[field] + updated[field]
        data[field] = list(dict.fromkeys(combined))
    return CVFields.model_validate(data)


def next_question(cv: CVFields) -> str:
    if not cv.full_name:
        return "Как се казвате, с име и фамилия?"
    if not cv.title:
        return "Каква длъжност заемате?"
    if not cv.email or not cv.phone:
        return "Как можем да се свържем с вас?"
    if not cv.location:
        return "Къде се намирате в момента?"
    if not cv.education:
        return "Какво образование имате?"
    if cv.years_of_experience is None:
        return "Колко години професионален опит имате?"
    if not cv.projects:
        return "Какви проекти имате изработени?"
    if not cv.skills:
        return "С кои технологии и инструменти работите?"
    if not cv.languages:
        return "Какви езици владеете и на какво ниво?"
    return "Благодаря! Събрах основните данни за вашето CV. Искате ли да добавите още подробности?"
