#!/usr/bin/env bash
# Asks the hub Argo CD to re-read Git now instead of waiting for its polling interval.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"; export KUBECONFIG="$ROOT/.local/kube/hub.yaml"
kubectl -n argocd annotate applications.argoproj.io --all argocd.argoproj.io/refresh=hard --overwrite >/dev/null
echo "refresh requested for $(kubectl -n argocd get applications.argoproj.io --no-headers | wc -l) applications"
