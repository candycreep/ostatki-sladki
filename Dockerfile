FROM python:3.13-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:python3.13-bookworm-slim /usr/local/bin/uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable

FROM base AS patched
# Apply security updates shipped since the base was published. The runtime
# cannot install Python packages and does not need pip's bundled dependencies.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip \
    && useradd --create-home --uid 10001 appuser
# Only PostgreSQL is supported. Remove SQLite and its optional Python extension.
RUN dpkg --purge libsqlite3-0 \
    && rm -f /usr/local/lib/python3.13/lib-dynload/_sqlite3*.so \
    && rm -rf /usr/local/lib/python3.13/sqlite3
# Copy the merged filesystem. Removed pip files and superseded packages must
# not travel in underlying layers of the distributed image.
FROM scratch AS runtime
COPY --from=patched / /
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:/usr/local/bin:/usr/bin:/bin"
WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY alembic.ini ./
COPY migrations/ ./migrations/
USER 10001
EXPOSE 8080
ARG APP_VERSION=0.0.0-dev
ENV APP_VERSION=$APP_VERSION
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8080/health', timeout=2).close()"]
CMD ["python", "-m", "ostatki"]
