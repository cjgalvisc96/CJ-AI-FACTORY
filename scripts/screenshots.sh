#!/usr/bin/env bash
# Captures the documentation screenshots from the running local factory with Playwright.
# Credentials are read from the emulator's Secrets Manager and passed through the environment.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"; cd "$ROOT"
export AWS_ENDPOINT_URL="${AWS_ENDPOINT_URL:-http://localhost:4566}" AWS_DEFAULT_REGION=us-east-1
secret() { AWS_ACCESS_KEY_ID="$(jq -r .access_key_id ".local/creds/$1.json")" AWS_SECRET_ACCESS_KEY="$(jq -r .secret_access_key ".local/creds/$1.json")" \
  aws secretsmanager get-secret-value --secret-id "$2" --query SecretString --output text; }
. .local/users.env
gitea="$(secret shared-tooling shared/gitea/admin)"; argocd="$(secret shared-tooling shared/argocd/admin)"; grafana="$(secret factory-dev factory/dev/grafana)"
export FACTORY_EMAIL=admin@factory.local FACTORY_PASSWORD
export GITEA_USER="$(jq -r .username <<<"$gitea")" GITEA_PASSWORD="$(jq -r .password <<<"$gitea")"
export ARGOCD_USER="$(jq -r '.username // "admin"' <<<"$argocd")" ARGOCD_PASSWORD="$(jq -r .password <<<"$argocd")"
export GRAFANA_USER="$(jq -r .username <<<"$grafana")" GRAFANA_PASSWORD="$(jq -r .password <<<"$grafana")"
export OUT="$ROOT/docs/screenshots"
cd tools/screenshots
[ -d node_modules ] || { npm install --no-audit --no-fund >/dev/null; npx playwright install chromium >/dev/null; }
node capture.mjs "$@"
