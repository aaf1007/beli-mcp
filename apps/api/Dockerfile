FROM python:3.14-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY . .
RUN uv sync --locked --no-dev

FROM base AS test
RUN uv sync --locked
CMD ["pytest"]

FROM base
USER nobody
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory restaurant_api.main:app_from_environment --host 0.0.0.0"]
