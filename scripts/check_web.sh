#!/usr/bin/env bash
# Run browser tests only on a fresh project with disposable test accounts.
set -euo pipefail
cd "$(dirname "$0")/.."
project="ostatki-web-test-$(openssl rand -hex 6)"
export API_PORT=${TEST_API_PORT:-18750} WEB_PORT=${TEST_WEB_PORT:-18751} API_BIND=127.0.0.1
export TEST_WEB_URL="http://127.0.0.1:$WEB_PORT" WEB_URL="http://127.0.0.1:$WEB_PORT"
stack() { docker compose -p "$project" --env-file /dev/null -f compose.yaml "$@"; }
trap 'stack down --volumes --remove-orphans --rmi local' EXIT
stack up -d --build --wait frontend api db cache broker mailpit
stack up -d --build --no-deps worker
for seed in seeds/*.sql frontend/demo.sql; do
  stack exec -T db psql -X -q -v ON_ERROR_STOP=1 -v web_test=1 -U ostatki -d ostatki < "$seed"
done
(
  cd frontend
  npm run test:contract
  npx playwright test
)
