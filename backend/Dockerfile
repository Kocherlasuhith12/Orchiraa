# Orchiraa backend image. Build from the repository root with: docker compose build
# Pinned by digest. Update the tag and digest together.
FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
# Install dependencies first so code changes reuse this layer.
COPY pyproject.toml requirements-win-py311.lock ./
RUN mkdir app && touch app/__init__.py \
    && python -m pip install -c requirements-win-py311.lock . \
    && python -m pip uninstall -y orchiraa

COPY app ./app
RUN python -m pip install --no-deps . \
    && python -m pip check \
    && rm -rf /build

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin orchiraa \
    && mkdir /data && chown orchiraa:orchiraa /data

WORKDIR /srv
USER orchiraa
ENV ORCHIRAA_DATABASE_PATH=/data/orchiraa.db
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# 0.0.0.0 inside the container only. Compose publishes the port on 127.0.0.1.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--timeout-graceful-shutdown", "5"]
