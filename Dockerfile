FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

# selecta comes from its Git repository
RUN apt-get update && apt-get install --no-install-recommends -y git && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first, so a code change doesn't reinstall them
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY jukebox ./jukebox
RUN uv sync --locked --no-dev --no-editable


FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DATA_PATH=/data
COPY --from=build /opt/venv /opt/venv

RUN useradd --system --home-dir /data --create-home jukebox
USER jukebox
WORKDIR /data
VOLUME /data

# The guest container runs jukebox.web.guest_app instead
CMD ["python", "-m", "jukebox.main"]
