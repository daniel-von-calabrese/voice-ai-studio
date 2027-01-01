FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

# Системни зависимости за OCR (Tesseract на български и английски) и аудио (FFmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-bul \
    tesseract-ocr-eng \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Инсталираме леките облачни зависимости
COPY requirements-cloud.txt .
RUN pip install --no-cache-dir -r requirements-cloud.txt

# Копираме кода на приложението
COPY . .

# Папка за SQLite базата данни
RUN mkdir -p /app/data

EXPOSE 8080

# Стартираме FastAPI сървъра на порта, зададен от Cloud Run / Azure ($PORT)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
