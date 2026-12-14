# Vixana server: the Studio (built web app) + API + both sign-in flows, behind Google sign-in.
#
#   docker compose up -d            (see docker-compose.yml and deploy/server/.env.example)
#
# Stage 1 builds the Studio; stage 2 is the Python runtime with the CPU engine (V5.7.1). Training data, models,
# users and sessions live in the /data volume. The TabICL checkpoint goes in /data/models/tabicl (see
# docs/release/SERVER.md); without it classification trains without TabICL and `vixana doctor` says so.
FROM node:24-bookworm-slim AS studio
WORKDIR /studio
COPY vixana/package.json vixana/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY vixana/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VIXANA_HOME=/data \
    VIXANA_MODELS_DIR=/data/models \
    VIXANA_AUTH_DB=/data/auth.sqlite3 \
    VIXANA_AUTH_MODE=google \
    VIXANA_STUDIO_DIST=/app/studio \
    VIXANA_SESSION_CONTAINERS_ENABLED=false \
    VIXANA_SESSION_WORKSPACE_ROOT=/data/sessions \
    MLFLOW_TRACKING_URI=file:///data/mlruns \
    VIXANA_HOST=0.0.0.0 \
    VIXANA_PORT=8765

RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 curl tini \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt deploy/server/requirements-server.txt /tmp/req/
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/req/requirements-server.txt

COPY backend /app/backend
COPY vixana_cli /app/vixana_cli
COPY bin /app/bin
# the engines' frozen configuration (read at run time)
COPY docs/release/v6.0.0_freeze.json docs/research/amlb_unseen_options.json docs/research/core_v5_7_freeze.json docs/research/core_v5_7_1_freeze.json docs/research/core_v5_7_1_final_freeze.json docs/research/v5_2_portfolio.json docs/research/vs_autogluon_v2_options.json docs/research/core_g1_final_freeze.json /app/docs/research/
COPY --from=studio /studio/dist /app/studio

RUN useradd --create-home --uid 10001 vixana \
 && mkdir -p /data /app/backend/outputs /app/backend/data /app/mlruns /app/.vixana_runtime /app/artifacts \
 && chown -R vixana:vixana /data /app/backend/outputs /app/backend/data /app/mlruns /app/.vixana_runtime /app/artifacts \
 && ln -s /app/bin/vixana /usr/local/bin/vixana

USER vixana
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8765/healthz || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "backend.serve"]
