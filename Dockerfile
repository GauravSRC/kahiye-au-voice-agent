FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.8.12 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"

FROM base AS api
RUN --mount=type=cache,target=/root/.cache/uv uv sync --link-mode copy --frozen --no-dev --extra api
COPY kahiye ./kahiye
COPY migrations ./migrations
COPY alembic.ini .
USER 10001
CMD ["sh","-c","exec uvicorn kahiye.api:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
