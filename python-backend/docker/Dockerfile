# One image for the API, the workers and the setup step. In dev the code is mounted over /app, so the
# virtualenv lives in /opt/venv where the mount can't hide it.
FROM python:3.13-slim

# ffmpeg decodes, cleans and encodes the audio
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils util-linux && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH=/opt/venv/bin:$PATH

WORKDIR /app
# Dependencies first, so a code change doesn't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project
COPY . .
