#!/usr/bin/env bash
set -euo pipefail
image=${1:?pass a local image}
shift
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  -v ostatki-trivy:/root/.cache -v "$PWD:/src:ro" -w /src \
  aquasec/trivy:0.53.0 image --scanners vuln --severity HIGH,CRITICAL \
  --ignorefile .trivyignore --exit-code 1 "$@" "$image"
