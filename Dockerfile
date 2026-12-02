# Meterbook — standalone image (also the base of the Home Assistant add-on)
#   docker build -t meterbook .
#   docker run -p 8099:8099 -v meterbook-data:/data meterbook

FROM node:22-alpine AS frontend
WORKDIR /src/frontend
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    METERBOOK_DATA_DIR=/data \
    METERBOOK_STATIC_DIR=/app/frontend/dist
WORKDIR /app
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
# Dependencies exactly as locked in uv.lock (versions and hashes), in their own layer
COPY backend/pyproject.toml backend/uv.lock backend/README.md* /app/backend/
RUN pip install --no-cache-dir "uv==0.12.0"     && uv export --project /app/backend --frozen --no-dev --no-emit-project --quiet -o /tmp/requirements.txt     && pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt     && pip uninstall -y uv     && rm /tmp/requirements.txt
COPY backend/src /app/backend/src
RUN pip install --no-cache-dir --no-deps /app/backend
COPY --from=frontend /src/frontend/dist /app/frontend/dist
EXPOSE 8099
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/api/health')" || exit 1
CMD ["uvicorn", "--factory", "meterbook.main:create_app", "--host", "0.0.0.0", "--port", "8099"]
