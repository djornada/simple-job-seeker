# Web UI image. compose.yaml at the repo root runs it with host networking
# and ./server mounted over /app, so state.db, config.toml and .env stay on
# the host. Dependencies live in /opt/venv, outside the mount, so they
# survive it.
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1 \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev && chown -R 1000:1000 /opt/venv
COPY --chown=1000:1000 . .
USER 1000:1000

CMD ["python3", "-m", "webapp"]
