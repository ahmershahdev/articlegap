# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS frontend
WORKDIR /source/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.12.17 AS uv

FROM python:3.14-slim-bookworm AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential default-libmysqlclient-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN <<'SH'
set -eu
uv sync --locked --no-build --no-dev --extra production --no-install-project --no-install-package mysqlclient
# Linux needs a native wheel for the single driver that ships a source archive.
python - <<'PY' > /tmp/mysqlclient.lock
import tomllib

with open("uv.lock", "rb") as lock:
    packages = tomllib.load(lock)["package"]
source = next(package["sdist"] for package in packages if package["name"] == "mysqlclient")
print(source["url"], "--hash=" + source["hash"])
PY
python -m pip wheel --no-deps --require-hashes --wheel-dir=/wheels -r /tmp/mysqlclient.lock
uv pip install --python /opt/venv/bin/python --no-build --no-deps /wheels/mysqlclient-*.whl
SH

FROM python:3.14-slim-bookworm AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=config.settings.local_docker
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home app \
    && mkdir -p staticfiles && chown app:app staticfiles
COPY --from=dependencies /opt/venv /opt/venv
COPY manage.py .
COPY accounts/ accounts/
COPY config/ config/
COPY gaps/ gaps/
COPY locale/ locale/
COPY --from=frontend /source/gaps/static/articlegap/ gaps/static/articlegap/
USER app
EXPOSE 8000
