.PHONY: install run test lint clean docker-build docker-run

PYTHON := .venv\Scripts\python.exe

install:
	uv pip install --python $(PYTHON) -r requirements.txt

run:
	$(PYTHON) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check .

clean:
	$(PYTHON) -c "import pathlib, shutil; [p.unlink() for p in pathlib.Path('.').rglob('*.pyc')]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]"

docker-build:
	docker build -t voice-ai-studio .

docker-run:
	docker run -p 8000:8000 voice-ai-studio
