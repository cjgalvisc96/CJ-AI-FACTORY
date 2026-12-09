#!/usr/bin/env bash
# Tears the whole local factory down. Floci goes first (it restarts child containers it
# still tracks), then every container, volume and network it created under the "cjf"
# namespace. Emulated AWS state, including the Terragrunt state buckets, lives in the
# Floci volume, so it goes too.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
docker rm -f cjf-floci >/dev/null 2>&1 || true
docker ps -aq --filter "name=^floci-aws-cjf-" | xargs -r docker rm -f >/dev/null
docker volume ls -q | grep -E '^(floci-aws-cjf-|cjf-)' | xargs -r docker volume rm >/dev/null 2>&1 || true
docker network ls --format '{{.Name}}' | grep -E '^(floci-aws-cjf-.*|cjf)$' | xargs -r docker network rm >/dev/null 2>&1 || true
rm -rf "$ROOT/.local/creds" "$ROOT/.local/kube" "$ROOT/.local/state"
find "$ROOT/infra-live" -type d \( -name .terragrunt-cache -o -name .terragrunt-stack \) -prune -exec rm -rf {} +
echo "factory substrate removed"
