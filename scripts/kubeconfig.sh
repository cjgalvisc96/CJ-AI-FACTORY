#!/usr/bin/env bash
# Usage: scripts/kubeconfig.sh <account> <cluster>   -> writes .local/kube/<cluster>.yaml and prints its path.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"; account="$1"; cluster="$2"
out="$ROOT/.local/kube/$cluster.yaml"; mkdir -p "$(dirname "$out")"
creds="$ROOT/.local/creds/$account.json"
export AWS_ACCESS_KEY_ID="$(jq -r .access_key_id "$creds")" AWS_SECRET_ACCESS_KEY="$(jq -r .secret_access_key "$creds")"
export AWS_ENDPOINT_URL="${AWS_ENDPOINT_URL:-http://localhost:4566}" AWS_DEFAULT_REGION=us-east-1
aws eks update-kubeconfig --name "$cluster" --kubeconfig "$out" --alias "$cluster" >/dev/null
# Bake the emulator credentials into the exec block so plain `kubectl --kubeconfig` works from any shell.
KUBECONFIG="$out" kubectl config set-credentials "$(KUBECONFIG="$out" kubectl config view -o jsonpath='{.users[0].name}')" \
  --exec-api-version=client.authentication.k8s.io/v1beta1 --exec-command=aws \
  --exec-arg=eks --exec-arg=get-token --exec-arg=--cluster-name --exec-arg="$cluster" --exec-arg=--region --exec-arg=us-east-1 \
  --exec-env=AWS_ACCESS_KEY_ID="$AWS_ACCESS_KEY_ID" --exec-env=AWS_SECRET_ACCESS_KEY="$AWS_SECRET_ACCESS_KEY" \
  --exec-env=AWS_ENDPOINT_URL="$AWS_ENDPOINT_URL" >/dev/null
chmod 600 "$out"; echo "$out"
