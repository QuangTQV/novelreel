FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM node:22-bookworm-slim AS node

FROM python:3.13-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates fontconfig fonts-noto-core fonts-noto-cjk libstdc++6 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm

# Công cụ AI muốn có sẵn, ví dụ AI_TOOLS="@anthropic-ai/claude-code"
ARG AI_TOOLS=""
RUN if [ -n "$AI_TOOLS" ]; then npm install -g --no-audit --no-fund $AI_TOOLS && rm -rf /root/.npm; fi

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never uv sync --locked
COPY LICENSE ./
COPY assets assets
COPY novelreel novelreel

# Mọi thứ cần giữ lại nằm trong /data.
RUN useradd --uid 1000 --no-create-home --home-dir /data/home app && mkdir -p /data/home && chown -R app /data
USER app
VOLUME /data
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app PYTHONUNBUFFERED=1 HOME=/data/home \
    DATA_DIR=/data ENV_FILE=/data/.env LOCAL_HOST=host.docker.internal
EXPOSE 8777
STOPSIGNAL SIGINT
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD ["python", "-c", "import sys; from novelreel.web import running; sys.exit(not running(8777))"]
ENTRYPOINT ["python", "-m", "novelreel"]
CMD ["web", "--host", "0.0.0.0"]
