#!/usr/bin/env bash
# Usage: scripts/tg.sh <dir under infra-live> <plan|apply|destroy> [extra terragrunt flags]
# Runs every unit under the directory (stacks are generated on the fly) and prints a short summary.
set -uo pipefail
ROOT="$(git rev-parse --show-toplevel)"; dir="$1"; cmd="$2"; shift 2
export TG_TF_PATH="${TG_TF_PATH:-tofu}" TG_NON_INTERACTIVE=true
args=(); [ "$cmd" != plan ] && args=(-auto-approve)
log="$ROOT/.local/logs/$(echo "$dir" | tr '/' '_')-$cmd.log"; mkdir -p "$(dirname "$log")"
cd "$ROOT/infra-live/$dir" && terragrunt run --all "$@" -- "$cmd" "${args[@]}" -no-color >"$log" 2>&1
rc=$?
grep -E 'Error:|Apply complete|Destroy complete|No changes|Plan:|Succeeded|Failed' "$log" | sed -E "s/\x1b\[[0-9;]*m//g; s/^[0-9:.]+ +(STDOUT|STDERR|INFO|ERROR) +//" | cut -c1-240 | sort | uniq -c | sort -rn | head -40
echo "exit=$rc log=$log"; exit $rc
