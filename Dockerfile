# syntax=docker/dockerfile:1

# ============================================================
# Stage 1: Builder — install deps + project with uv
# ============================================================
FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim AS builder

WORKDIR /app

# Layer 1: install dependencies only (cached until pyproject.toml / lock changes)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Layer 2: copy source and install the project itself
COPY . .
RUN uv sync --frozen --no-dev

# ============================================================
# Stage 2: Runtime — minimal Python image
# ============================================================
FROM python:3.11-slim-bookworm

RUN groupadd -r ecoagent && useradd -r -g ecoagent -d /app -s /sbin/nologin ecoagent

WORKDIR /app

# Copy .venv (contains all deps + installed project)
COPY --from=builder /app/.venv /app/.venv

# Copy only what's needed at runtime
COPY --from=builder /app/ecoagent /app/ecoagent
COPY --from=builder /app/ui /app/ui

ENV \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Create runtime data directory with correct ownership
RUN mkdir -p /app/data && chown ecoagent:ecoagent /app/data

USER ecoagent

EXPOSE 8000

CMD ["sh", "-c", "mkdir -p /app/data && exec uvicorn ecoagent.api.main:app --host 0.0.0.0 --port 8000"]
