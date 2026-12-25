#!/usr/bin/env bash
# Private demo using the same accounts, data and loopback bindings as 6A.
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/start_async_demo.sh
export COMPOSE_PROJECT_NAME=ostatki-6a
export APP_VERSION
APP_VERSION=$(git rev-parse --short HEAD)
stack() {
  docker compose --env-file .env.6a -f compose.yaml -f compose.demo.yaml "$@"
}
stack exec -T db psql -X -q -v ON_ERROR_STOP=1 -U ostatki -d ostatki < frontend/demo.sql
stack up -d --build --no-deps --wait frontend
curl -fsS "http://127.0.0.1:${WEB_PORT:-8090}/api/health"
printf '\nhttp://127.0.0.1:%s/\n' "${WEB_PORT:-8090}"
