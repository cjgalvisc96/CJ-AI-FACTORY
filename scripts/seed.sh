#!/usr/bin/env bash
# Seeds everything that sits between "infrastructure applied" and "factory running":
#   - the Git repositories in Gitea (this monorepo's directories become the plan's repos)
#   - CI configuration (registry variables, signing key, status token) and the runner's token
#   - demo sign-in users in the single sign-on (Keycloak)
# Idempotent. Repositories the factory writes to (demo-app, gitops-demo) are seeded once and
# never overwritten; pass --reseed to replace them.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"; cd "$ROOT"
RESEED=false; [ "${1:-}" = "--reseed" ] && RESEED=true
export AWS_ENDPOINT_URL="${AWS_ENDPOINT_URL:-http://localhost:4566}" AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1
as() { AWS_ACCESS_KEY_ID="$(jq -r .access_key_id ".local/creds/$1.json")" AWS_SECRET_ACCESS_KEY="$(jq -r .secret_access_key ".local/creds/$1.json")" "${@:2}"; }
secret() { as "$1" aws secretsmanager get-secret-value --secret-id "$2" --query SecretString --output text; }

GITEA=http://gitea.cjf.localtest.me ORG=factory
admin="$(secret shared-tooling shared/gitea/admin)"; bot="$(secret shared-tooling shared/gitea/factory-bot)"
ADMIN_USER="$(jq -r .username <<<"$admin")" ADMIN_PASS="$(jq -r .password <<<"$admin")"
BOT_USER="$(jq -r .username <<<"$bot")" BOT_PASS="$(jq -r .password <<<"$bot")"
api() { curl -sS -u "$ADMIN_USER:$ADMIN_PASS" -H 'Content-Type: application/json' -X "$1" "$GITEA/api/v1$2" "${@:3}"; }
. .local/images.env

# --- repositories --------------------------------------------------------------------------
push() { # <repo> <source dir> <sync|once>
  local repo="$1" src="$2" mode="$3" work; work="$(mktemp -d)"
  git clone -q "http://$ADMIN_USER:$ADMIN_PASS@${GITEA#http://}/$ORG/$repo.git" "$work" 2>/dev/null
  if [ "$mode" = once ] && [ "$RESEED" = false ] && git -C "$work" rev-parse -q --verify HEAD >/dev/null; then
    echo "repo $repo: already seeded"; rm -rf "$work"; return
  fi
  find "$work" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
  # Only what this monorepo tracks or would track: no caches, state or build output.
  (cd "$src" && git ls-files -co --exclude-standard -z . | rsync -a --ignore-missing-args --from0 --files-from=- . "$work/")
  { grep -rlZ '__[A-Z]*_DIGEST__' "$work" --exclude-dir=.git 2>/dev/null || true; } | xargs -0 -r sed -i \
    "s/__PLATFORM_DIGEST__/$PLATFORM_DIGEST/g; s/__GUI_DIGEST__/$GUI_DIGEST/g; s/__RUNNER_DIGEST__/$RUNNER_DIGEST/g"
  git -C "$work" add -A
  if git -C "$work" diff --cached --quiet; then echo "repo $repo: up to date"; else
    git -C "$work" -c user.name=bootstrap -c user.email=bootstrap@factory.local commit -q -m "Sync from the factory monorepo"
    git -C "$work" push -q origin HEAD:main; echo "repo $repo: pushed"
  fi
  rm -rf "$work"
}
push infra-modules infra-modules sync
push infra-live infra-live sync
push platform platform sync
push gitops-factory repos/gitops-factory sync
push gitops-demo repos/gitops-demo once
push demo-app repos/demo-app once

# --- CI configuration ------------------------------------------------------------------------
mkdir -p .local/cosign
if [ ! -f .local/cosign/cosign.key ]; then
  export COSIGN_PASSWORD="$(openssl rand -hex 16)"; echo "$COSIGN_PASSWORD" > .local/cosign/password
  docker run --rm -u "$(id -u)" -e COSIGN_PASSWORD -v "$ROOT/.local/cosign:/keys" -w /keys --entrypoint cosign \
    "000000000000.dkr.ecr.us-east-1.localhost:4566/factory/runner@$RUNNER_DIGEST" generate-key-pair >/dev/null 2>&1
fi
variable() { api POST "/orgs/$ORG/actions/variables/$1" -d "$(jq -n --arg v "$2" '{value:$v}')" -o /dev/null -w '' || true
             api PUT "/orgs/$ORG/actions/variables/$1" -d "$(jq -n --arg n "$1" --arg v "$2" '{name:$n,value:$v}')" -o /dev/null; }
ci_secret() { api PUT "/orgs/$ORG/actions/secrets/$1" -d "$(jq -n --arg v "$2" '{data:$v}')" -o /dev/null; }
variable REGISTRY 000000000000.dkr.ecr.us-east-1.localhost.floci.io:4566
variable PULL_REGISTRY 000000000000.dkr.ecr.us-east-1.amazonaws.com
variable BASE_IMAGE 000000000000.dkr.ecr.us-east-1.localhost.floci.io:4566/factory/base-python@$BASE_DIGEST
ci_secret COSIGN_PRIVATE_KEY "$(cat .local/cosign/cosign.key)"
ci_secret COSIGN_PASSWORD "$(cat .local/cosign/password)"
curl -sS -u "$BOT_USER:$BOT_PASS" -X DELETE "$GITEA/api/v1/users/$BOT_USER/tokens/ci-status" -o /dev/null
ci_secret FACTORY_STATUS_TOKEN "$(curl -sS -u "$BOT_USER:$BOT_PASS" -H 'Content-Type: application/json' \
  -X POST "$GITEA/api/v1/users/$BOT_USER/tokens" -d '{"name":"ci-status","scopes":["write:repository"]}' | jq -r .sha1)"
echo "ci: variables, signing key and status token set"

# demo-app: changes reach main only through a pull request with a green required check, and
# only a person may merge it: the factory's bot is not on the merge list
# (the bootstrap administrator may still push, to seed and repair the repository).
protection="$(jq -n --arg admin "$ADMIN_USER" '{branch_name:"main", rule_name:"main", enable_push:true, enable_push_whitelist:true, push_whitelist_usernames:[$admin], enable_merge_whitelist:true,
  merge_whitelist_usernames:[$admin], enable_status_check:true, status_check_contexts:["ci / verify (pull_request)"], block_on_outdated_branch:false}')"
api POST "/repos/$ORG/demo-app/branch_protections" -d "$protection" -o /dev/null
api PATCH "/repos/$ORG/demo-app/branch_protections/main" -d "$protection" -o /dev/null
echo "demo-app: main is protected"

# Runner registration token (minted by Gitea): the one secret the hub's GitOps tree cannot carry.
token="$(api POST /admin/actions/runners/registration-token | jq -r .token)"
export KUBECONFIG="$ROOT/.local/kube/hub.yaml"
kubectl create namespace gitea-runner --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n gitea-runner create secret generic runner-registration --from-literal=token="$token" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "runner: registration secret applied"

# --- ticket tracker ---------------------------------------------------------------------------
# Kanboard ships with a well-known administrator. Replace it with one whose password is in
# Secrets Manager; agents never use either, they have the API token.
tracker="$(secret shared-tooling shared/kanboard/admin)"; TICKETS="$(jq -r .url <<<"$tracker")"
board() { curl -sS -u "jsonrpc:$(jq -r .token <<<"$tracker")" -H 'Content-Type: application/json' "$TICKETS/jsonrpc.php" \
  -d "$(jq -n --arg m "$1" --argjson p "$2" '{jsonrpc: "2.0", id: 1, method: $m, params: $p}')" | jq -c .result; }
tracker_admin="$(jq -r .username <<<"$tracker")"
if [ "$(board getUserByName "$(jq -n --arg u "$tracker_admin" '{username: $u}')")" = null ]; then
  board createUser "$(jq -c '{username, password, role: "app-admin"}' <<<"$tracker")" >/dev/null
fi
default_admin="$(board getUserByName '{"username":"admin"}' | jq -r '.id // empty')"
[ -z "$default_admin" ] || board removeUser "$(jq -n --argjson id "$default_admin" '{user_id: $id}')" >/dev/null
echo "tickets: administrator $tracker_admin (password in shared/kanboard/admin), default account removed"

# --- sign-in users -----------------------------------------------------------------------------
sso="$(secret shared-tooling shared/keycloak/admin)"; SSO="$(jq -r .url <<<"$sso")"
sso_token="$(curl -fsS "$SSO/realms/master/protocol/openid-connect/token" -d grant_type=password -d client_id=admin-cli \
  --data-urlencode "username=$(jq -r .username <<<"$sso")" --data-urlencode "password=$(jq -r .password <<<"$sso")" | jq -r .access_token)"
realm() { curl -sS -H "Authorization: Bearer $sso_token" -H 'Content-Type: application/json' -X "$1" "$SSO/admin/realms/factory$2" "${@:3}"; }
[ -f .local/users.env ] || printf 'FACTORY_PASSWORD=%s\n' "Cj-$(openssl rand -hex 8)!" > .local/users.env
. .local/users.env
user() { # <email> <groups...>
  local id group
  # Answers 409 when the user exists; the password and the groups are set either way.
  realm POST /users -o /dev/null -d "$(jq -n --arg e "$1" '{username: $e, email: $e, emailVerified: true, enabled: true, firstName: ($e | split("@")[0]), lastName: "Factory"}')"
  id="$(realm GET "/users?exact=true&username=$1" | jq -er '.[0].id')"
  realm PUT "/users/$id/reset-password" -d "$(jq -n --arg p "$FACTORY_PASSWORD" '{type: "password", value: $p, temporary: false}')"
  for group in "${@:2}"; do realm PUT "/users/$id/groups/$(realm GET "/groups?exact=true&search=$group" | jq -er '.[0].id')"; done
}
user admin@factory.local admins approvers prod-approvers
user approver@factory.local approvers
user viewer@factory.local viewers
echo "users: admin@ approver@ viewer@factory.local (password in .local/users.env)"
