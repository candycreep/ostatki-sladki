#!/usr/bin/env bash
# Run in a private release directory on the stand. Compose project and data span releases.
set -euo pipefail
tag=${1:?expected sha tag}
migrate=${2:?expected true or false}
include_web=${3:-false}
log=${DEPLOY_LOG:-../deployments.log}
record_result() {
  result=$?
  printf '%s tag=%s migrate=%s web=%s exit=%s\n' "$(date -u +%FT%TZ)" "$tag" "$migrate" "$include_web" "$result" >> "$log"
}
trap record_result EXIT
[[ "$tag" =~ ^sha-[0-9a-f]{7}$ ]]
[[ "$migrate" == true || "$migrate" == false ]]
[[ "$include_web" == true || "$include_web" == false ]]
export IMAGE_TAG="$tag"
files=(-f compose.prod.yaml)
if [[ "$include_web" == true ]]; then
  files+=(-f compose.web.yaml)
fi
stack() { docker compose --env-file .env "${files[@]}" "$@"; }
consumers_ready() {
    stack exec -T broker rabbitmqctl -q list_queues name consumers | awk '
        $1 == "ostatki.notifications" && $2 > 0 { mail=1 }
        $1 == "ostatki.invalidate" && $2 > 0 { cache=1 }
        END { exit !(mail && cache) }'
}
refuse() { echo "$1" >&2; exit 1; }
# Check the host first: a refusal here leaves the running release and the schema untouched.
docker version >/dev/null || refuse "Docker is not available to $(id -un)"
docker compose up --help | grep -e --wait-timeout >/dev/null \
  || refuse "Docker Compose v2 with up --wait-timeout is required"
stack config -q
stack pull api worker
if [[ "$include_web" == true ]]; then stack pull frontend; fi
# The service's own check: it names the broken settings and never prints their values.
stack run --no-deps --rm -T api \
  python -c 'from ostatki.__main__ import _settings_or_exit as check; check()' \
  || refuse "Image $tag does not start on this host ($(uname -m)) with these settings"
if [[ "$include_web" == true ]]; then
  stack run --no-deps --rm -T frontend true \
    || refuse "Web image $tag does not start on this host ($(uname -m))"
fi
stack up -d --wait --wait-timeout 100 db cache broker mailpit
if [[ "$migrate" == true ]]; then
  stack run --no-deps --rm -T api alembic upgrade head
fi
stack up -d --no-deps api worker
for attempt in {1..45}; do
  if stack exec -T api python -c '
import json, sys, urllib.request
with urllib.request.urlopen("http://localhost:8080/version", timeout=2) as response:
    assert json.load(response)["version"] == sys.argv[1]
' "$tag" 2>/dev/null && consumers_ready; then
    if [[ "$include_web" == true ]]; then
      stack up -d --no-deps --wait frontend
      stack exec -T frontend wget -qO- http://127.0.0.1/api/version | grep -Fq "$tag"
    fi
    exit 0
  fi
  sleep 2
done
echo "New release did not become available" >&2
exit 1
