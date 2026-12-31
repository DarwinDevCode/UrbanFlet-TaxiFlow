FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.lock ./
# --no-deps: el archivo ya incluye todas las dependencias, salvo Motor, que
# mongomock-motor declara pero no necesita para funcionar.
RUN pip install --no-cache-dir --no-deps -r requirements.lock
COPY src ./src
COPY tests ./tests
COPY scripts ./scripts
RUN pip install --no-cache-dir --no-deps -e .

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
