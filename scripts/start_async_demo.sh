#!/usr/bin/env bash
# Start a private demo on a machine with Docker Compose. Keep state between runs.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
export COMPOSE_PROJECT_NAME=ostatki-6a
export APP_VERSION
APP_VERSION=$(git rev-parse --short HEAD)
export API_BIND=127.0.0.1
export API_PORT=${API_PORT:-8080}
# Compose gives exported variables precedence over --env-file. A shell used
# for QA must not replace the credentials of the persistent demo volumes.
unset BROKER_PASSWORD JWT_SECRET
secrets=.env.6a
if [[ ! -f "$secrets" ]]; then
    jwt=$(openssl rand -hex 32)
    password=$(openssl rand -hex 24)
    (set -C; printf 'JWT_SECRET=%s\nBROKER_PASSWORD=%s\n' "$jwt" "$password" > "$secrets")
fi
stack() {
    docker compose --env-file "$secrets" -f compose.yaml -f compose.demo.yaml "$@"
}
stack up -d --build --wait api db cache mailpit broker
stack up -d --build --no-deps worker
stack exec -T db psql -v ON_ERROR_STOP=1 -q -U ostatki -d ostatki < seeds/01_bakeries.sql
# Keep an independent random password for each demo user. Load a fresh demo only.
accounts=.env.6a-accounts
if [[ ! -f "$accounts" ]]; then
    (set -C; stack exec -T api python -c '
from secrets import token_urlsafe
for email in ("buyer1@example.com", "buyer2@example.com", "admin@kolosok.example.com",
              "seller@kolosok.example.com", "admin@hlebnitsa.example.com"):
    print(email, token_urlsafe(24))
' > "$accounts")
fi
# The seed and replacement hashes commit together, so public logins never become valid.
stack exec -T api python -c '
import asyncio
import os
import sys
import asyncpg
from argon2 import PasswordHasher

async def seed():
    credentials = dict(sys.stdin.readline().split() for _ in range(5))
    sql = sys.stdin.read()
    db = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        async with db.transaction():
            if await db.fetchval("SELECT EXISTS (SELECT FROM accounts)"):
                return
            await db.execute(sql)
            if set(credentials) != {r["email"] for r in await db.fetch("SELECT email FROM accounts")}:
                raise ValueError("unexpected demo accounts")
            hasher = PasswordHasher()
            for email, password in credentials.items():
                await db.execute("UPDATE accounts SET password_hash=$1 WHERE email=$2",
                                 hasher.hash(password), email)
    finally:
        await db.close()

asyncio.run(seed())
' < <(cat "$accounts" seeds/02_accounts.sql)
consumers_ready() {
    stack exec -T broker rabbitmqctl -q list_queues name consumers | awk '
        $1 == "ostatki.notifications" && $2 > 0 { mail=1 }
        $1 == "ostatki.invalidate" && $2 > 0 { cache=1 }
        END { exit !(mail && cache) }'
}
for attempt in {1..15}; do
    if consumers_ready; then break; fi
    if [[ "$attempt" == 15 ]]; then
        echo "Worker is not consuming both queues. Check broker credentials and worker logs." >&2
        exit 1
    fi
    sleep 1
done
stack ps -a
curl -fsS "http://127.0.0.1:$API_PORT/health"
curl -fsS "http://127.0.0.1:$API_PORT/version"
printf '\nCredentials: %s (keep private).\n' "$accounts"
