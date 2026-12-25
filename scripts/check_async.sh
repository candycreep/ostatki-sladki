#!/usr/bin/env bash
# Use an isolated Compose project; never reuse an existing database or queues.
set -euo pipefail
cd "$(dirname "$0")/.."
export ASYNC_TEST_PROJECT="sladki6-qa-$$"
export LOCAL_DB_PORT=57432 API_PORT=8080 API_BIND=127.0.0.1
export BROKER_PASSWORD=local-rabbit
files=(-f compose.yaml -f compose.local.yaml)
build=(--build)
if [[ ${CHECKED_IMAGE:-} == yes ]]; then
  files+=(-f compose.ci.yaml)
  build=(--no-build)
fi
stack() {
  docker compose -p "$ASYNC_TEST_PROJECT" "${files[@]}" "$@"
}
if [ -n "$(stack ps --all --quiet)" ] || [ -n "$(docker volume ls -q --filter "label=com.docker.compose.project=$ASYNC_TEST_PROJECT")" ]; then
  echo "Choose a fresh test project" >&2
  exit 1
fi
cleanup() {
  result=$?
  if [ "$result" -ne 0 ]; then
    stack logs --tail 40 api worker || true
  fi
  stack down -v
}
trap cleanup EXIT

stack up -d --wait broker cache mailpit db
TEST_BROKER_URL=amqp://ostatki:local-rabbit@127.0.0.1:5672/ \
TEST_CACHE_URL=redis://127.0.0.1:6379/1 \
  uv run --frozen pytest tests/integration/test_resilience.py -v
stack up -d "${build[@]}" --wait api db cache mailpit broker
stack up -d "${build[@]}" --no-deps worker
for seed in seeds/*.sql; do
  stack exec -T db psql -X -q -v ON_ERROR_STOP=1 -U ostatki -d ostatki < "$seed"
done
uv run --frozen pytest tests/e2e/test_async_stack.py -s -v
