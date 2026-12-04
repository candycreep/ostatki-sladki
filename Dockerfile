FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

# uv: compile bytecode at build time, copy files instead of linking from the cache.
# Python: unbuffered output, so log lines reach `docker logs` immediately.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependencies first, as a separate layer: it is reused from the cache
# until pyproject.toml or uv.lock change. --frozen: exactly what is locked.
# --no-dev: test and lint tools stay out of the image.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Code last: it changes most often. README.md is read by the package build.
COPY README.md ./
COPY src/ ./src/
RUN uv sync --frozen --no-dev

# Migrations travel with the code that needs them: one image, one version of the
# schema. They are run by the one-off service `migrate` (compose.yaml), not at start-up
COPY alembic.ini ./
COPY migrations/ ./migrations/

# The process does not need root
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8080

# The version is set at build time: --build-arg APP_VERSION=$(git describe --tags --always)
ARG APP_VERSION=0.0.0-dev
ENV APP_VERSION=$APP_VERSION

CMD ["python", "-m", "ostatki"]
