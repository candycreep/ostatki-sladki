#!/usr/bin/env bash
# Manual, one-time provisioning on a dedicated *empty* training stand only.
# Run from the release directory. No credentials travel through GitHub Actions.
set -euo pipefail
umask 077
[[ ${1:-} == --empty-training-stand ]] || { echo 'Expected --empty-training-stand' >&2; exit 2; }
stack() { docker compose --env-file .env -f compose.prod.yaml "$@"; }
for file in 01_bakeries.sql 02_accounts.sql demo.sql; do test -s "$file"; done
credentials="$HOME/ostatki/.env.staging-accounts"
mkdir -p "$HOME/ostatki"
# Refuse to overwrite an existing credential file, including on concurrent runs.
set -C
cat 01_bakeries.sql 02_accounts.sql | stack exec -T api python -c '
import asyncio, os, secrets, sys
import asyncpg
from argon2 import PasswordHasher

async def main():
    db = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        async with db.transaction():
            await db.execute("LOCK TABLE accounts, bakeries IN EXCLUSIVE MODE NOWAIT")
            if await db.fetchval("SELECT EXISTS(SELECT FROM accounts) OR EXISTS(SELECT FROM bakeries)"):
                raise SystemExit("Training database must be empty")
            await db.execute(sys.stdin.read())
            hasher = PasswordHasher()
            for email in await db.fetch("SELECT email FROM accounts ORDER BY email"):
                password = secrets.token_urlsafe(24)
                await db.execute("UPDATE accounts SET password_hash=$1 WHERE email=$2",
                                 hasher.hash(password), email[0])
                print(email[0], password, flush=True)
    finally:
        await db.close()

asyncio.run(main())
' > "$credentials"
stack exec -T db sh -ec 'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < demo.sql
printf 'Demo ready. Read credentials privately in %s\n' "$credentials"
