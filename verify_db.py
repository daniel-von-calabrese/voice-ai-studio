import sqlite3
from pathlib import Path

db_path = Path("voice_sessions.db")

if not db_path.exists():
    print("❌ Грешка: voice_sessions.db не е намерен в текущата директория!")
    exit(1)

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# 1. Проверка на WAL режима и foreign keys
journal = cur.execute("PRAGMA journal_mode;").fetchone()[0]
fk = cur.execute("PRAGMA foreign_keys;").fetchone()[0]
print(f"⚙️ Journal mode: {journal} | Foreign keys: {fk}")

# 2. Проверка на наличните таблици
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
print(f"📋 Таблици в базата: {tables}")

# 3. Брой разговори и последните 3 записа
if "conversations" in tables:
    conv_count = cur.execute("SELECT COUNT(*) FROM conversations;").fetchone()[0]
    print(f"💬 Общо разговори: {conv_count}")
    recent_convs = cur.execute(
        "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC LIMIT 3;"
    ).fetchall()
    for c in recent_convs:
        print(f"   -> ID: {c[0]} | Заглавие: {c[1]} | Обновен: {c[2]}")

# 4. Брой ходове (turns) и проверка за кеширани изображения (image_hash)
if "turns" in tables:
    turn_count = cur.execute("SELECT COUNT(*) FROM turns;").fetchone()[0]
    cached_imgs = cur.execute(
        "SELECT COUNT(*) FROM turns WHERE image_hash IS NOT NULL AND image_description IS NOT NULL;"
    ).fetchone()[0]
    print(f"🔄 Общо съобщения (turns): {turn_count} | Кеширани визуални описания: {cached_imgs}")

    last_vision = cur.execute(
        "SELECT image_hash, substr(image_description, 1, 80), vision_ms FROM turns "
        "WHERE image_hash IS NOT NULL ORDER BY id DESC LIMIT 2;"
    ).fetchall()
    for v in last_vision:
        print(f"   🖼️ Hash: {v[0][:12]}... | Време: {v[2]} ms | Описание: {v[1]}...")

conn.close()
print("✅ Проверката на базата данни приключи успешно!")
