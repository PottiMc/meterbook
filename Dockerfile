# Meterbook — standalone image (also the base of the Home Assistant add-on)
#   docker build -t meterbook .
#   docker run -p 8099:8099 -v meterbook-data:/data meterbook

# The frontend is the same on every platform: build it natively, not under emulation
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend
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
# set by the image workflow; Home Assistant reads the io.hass labels of an app image. Declared after
# the RUN steps: a build argument is part of every later RUN's cache key, so a new version would
# rebuild all layers.
ARG BUILD_VERSION=dev
ARG BUILD_ARCH=amd64
# io.hass.type is "app" since apps replaced add-ons ("addon" is the legacy value; the Supervisor
# accepts both). The OCI description is what the GitHub package page shows.
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}" \
      org.opencontainers.image.title="Meterbook" \
      org.opencontainers.image.description="Self-hosted meter reading and utility cost tracker with Home Assistant integration" \
      org.opencontainers.image.version="${BUILD_VERSION}" \
      org.opencontainers.image.url="https://github.com/PottiMc/meterbook" \
      org.opencontainers.image.source="https://github.com/PottiMc/meterbook" \
      org.opencontainers.image.documentation="https://github.com/PottiMc/meterbook#readme" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
EXPOSE 8099
VOLUME ["/data"]
# Home Assistant's Supervisor shows an app with a healthcheck as "starting" until the first check
# passes. Docker runs the first check only after --interval, so without --start-interval every start
# took a minute. During --start-period it checks every 2 s, and failures there do not count as unhealthy.
HEALTHCHECK --interval=60s --timeout=5s --start-period=120s --start-interval=2s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/api/health')" || exit 1
# exits with code 0 after a graceful SIGTERM shutdown (see meterbook/serve.py)
CMD ["python", "-m", "meterbook.serve"]
