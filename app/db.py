# import os
# from datetime import datetime
#
# from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, create_engine
# from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
#
# url = os.getenv("DATABASE_URL", "sqlite:///./voice_sessions.db")
# engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite:") else {})
# SessionLocal = sessionmaker(engine, expire_on_commit=False)
#
#
# class Base(DeclarativeBase):
#     pass
#
#
# class Conversation(Base):
#     __tablename__ = "conversations"
#     id: Mapped[str] = mapped_column(String(36), primary_key=True)
#     mode: Mapped[str] = mapped_column(String(32), default="cv")
#     state_json: Mapped[str] = mapped_column(Text, default="{}")
#     created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now())
#
#
# class Turn(Base):
#     __tablename__ = "turns"
#     id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
#     conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
#     user_text: Mapped[str] = mapped_column(Text)
#     assistant_text: Mapped[str] = mapped_column(Text)
#     stt_ms: Mapped[float] = mapped_column(default=0.0)
#     llm_ms: Mapped[float] = mapped_column(default=0.0)
#     tts_ms: Mapped[float] = mapped_column(default=0.0)
#     created_at: Mapped[datetime] = mapped_column(DateTime)
#
#
# # class Session(Base):
# #     __tablename__ = "sessions"
# #     id = Column(Integer, primary_key=True)
# #     mode = Column(String)
# #     timestamp = Column(DateTime, default=datetime.utcnow)
#
#
# Base.metadata.create_all(bind=engine)

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./voice_sessions.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite:") else {},
    pool_pre_ping=True,
)

# Активиране на WAL режим и Foreign Keys за SQLite (предотвратява "database is locked")
if DATABASE_URL.startswith("sqlite:"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(120), default="Нов разговор")
    mode: Mapped[str] = mapped_column(String(32), default="cv", index=True)
    state_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    turns: Mapped[list["Turn"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Turn.id",
    )


class Turn(Base):
    __tablename__ = "turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    user_text: Mapped[str] = mapped_column(Text, default="")
    assistant_text: Mapped[str] = mapped_column(Text, default="")

    # Мултимодални полета (LLaVA)
    image_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    image_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Метрики за производителност (в милисекунди)
    stt_ms: Mapped[float] = mapped_column(Float, default=0.0)
    vision_ms: Mapped[float] = mapped_column(Float, default=0.0)
    llm_ms: Mapped[float] = mapped_column(Float, default=0.0)
    tts_ms: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    conversation: Mapped["Conversation"] = relationship(back_populates="turns")


# --- Управление на сесии ---

@contextmanager
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


# --- Помощни CRUD функции ---

def get_or_create_conversation(conversation_id: str, mode: str = "cv") -> Conversation:
    with get_db() as db:
        conv = db.get(Conversation, conversation_id)
        if not conv:
            conv = Conversation(id=conversation_id, mode=mode)
            db.add(conv)
            db.flush()
        return conv


def update_conversation_mode(conversation_id: str, mode: str, state: dict[str, Any] | None = None) -> None:
    with get_db() as db:
        conv = db.get(Conversation, conversation_id)
        if conv:
            conv.mode = mode
            if state is not None:
                conv.state_json = json.dumps(state, ensure_ascii=False)
            conv.updated_at = utc_now()


def add_turn(
    conversation_id: str,
    user_text: str,
    assistant_text: str,
    *,
    mode: str = "cv",
    image_hash: str | None = None,
    image_description: str | None = None,
    stt_ms: float = 0.0,
    vision_ms: float = 0.0,
    llm_ms: float = 0.0,
    tts_ms: float = 0.0,
) -> Turn:
    with get_db() as db:
        conv = db.get(Conversation, conversation_id)
        if not conv:
            conv = Conversation(id=conversation_id, mode=mode)
            db.add(conv)
            db.flush()

        # Автоматично заглавие от първото потребителско съобщение
        if conv.title == "Нов разговор" and user_text.strip():
            conv.title = user_text.strip()[:60]

        conv.updated_at = utc_now()

        turn = Turn(
            conversation_id=conversation_id,
            user_text=user_text,
            assistant_text=assistant_text,
            image_hash=image_hash,
            image_description=image_description,
            stt_ms=round(stt_ms, 2),
            vision_ms=round(vision_ms, 2),
            llm_ms=round(llm_ms, 2),
            tts_ms=round(tts_ms, 2),
        )
        db.add(turn)
        db.flush()
        return turn


def get_recent_turns(conversation_id: str, limit: int = 20) -> list[Turn]:
    with get_db() as db:
        turns = (
            db.query(Turn)
            .filter(Turn.conversation_id == conversation_id)
            .order_by(Turn.id.desc())
            .limit(limit)
            .all()
        )
        return list(reversed(turns))


def find_cached_vision_in_db(image_hash: str) -> str | None:
    """Търси вече записано описание на снимка по SHA-256 хеш (персистентен кеш между рестарти)."""
    with get_db() as db:
        turn = (
            db.query(Turn)
            .filter(Turn.image_hash == image_hash, Turn.image_description.isnot(None))
            .order_by(Turn.id.desc())
            .first()
        )
        return turn.image_description if turn else None


init_db()
