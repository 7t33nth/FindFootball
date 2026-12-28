FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/bot/.venv/bin:$PATH" PYTHONUNBUFFERED=1

WORKDIR /bot
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache

COPY alembic.ini ./
COPY migrations ./migrations
COPY scripts ./scripts
COPY app ./app

RUN useradd --system bot
USER bot

# exec отдаёт сигнал остановки боту, а не оболочке
CMD ["sh", "-c", "alembic upgrade head && exec python -m app.main"]
