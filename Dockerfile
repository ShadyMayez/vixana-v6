FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIXANA_BACKEND_ROLE=worker \
    VIXANA_SESSION_CONTAINERS_ENABLED=false

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential chromium curl git libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt
COPY backend/browser_worker/requirements.txt /app/backend/browser_worker/requirements.txt
RUN python -m venv /opt/vixana-browser \
    && /opt/vixana-browser/bin/pip install --no-cache-dir -r /app/backend/browser_worker/requirements.txt

COPY backend /app/backend

RUN mkdir -p /app/backend/outputs /app/backend/data /app/mlruns /app/.vixana_runtime/obsidian/Memory

RUN useradd --create-home --shell /usr/sbin/nologin vixana \
    && chown -R vixana:vixana /app

ENV VIXANA_BROWSER_USE_PYTHON=/opt/vixana-browser/bin/python

USER vixana

EXPOSE 8765

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8765"]
