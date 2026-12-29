FROM python:3.12-slim AS base
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1

FROM base AS release
COPY src/ src/
COPY infra/bootstrap.py bootstrap.py
FROM base AS development
