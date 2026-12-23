# Dockerfile
FROM python:3.12-slim

WORKDIR /app

# Копиране на pyproject.toml и инсталиране на зависимости
COPY pyproject.toml .
RUN pip install pip -U
RUN pip install -e .

# Копиране на кода
COPY . .

# Експоузване на порт
EXPOSE 8000

# Стартиране на приложението
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
