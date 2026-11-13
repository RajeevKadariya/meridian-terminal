# syntax=docker/dockerfile:1
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MERIDIAN_HOST=0.0.0.0 \
    MERIDIAN_PORT=8420 \
    MERIDIAN_DATA_DIR=/data \
    MERIDIAN_STATIC_DIR=/app/web \
    MERIDIAN_CONTACT=set-me@example.com \
    MERIDIAN_BACKGROUND=true

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY meridian ./meridian
COPY web ./web

RUN python -m pip install --upgrade pip \
    && python -m pip install . \
    && groupadd --gid 10001 meridian \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin meridian \
    && mkdir -p /data \
    && chown -R meridian:meridian /data /app

USER meridian

EXPOSE 8420

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8420/api/v1/health', timeout=4)"

CMD ["meridian"]
