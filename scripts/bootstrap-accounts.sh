#!/usr/bin/env bash
# Mints one terragrunt-deployer IAM access key per emulated account and writes it to
# .local/creds/<account>.json, and creates that account's versioned, encrypted state
# bucket (Terragrunt's own backend bootstrap calls the public STS endpoint, which an
# emulator cannot answer). On real AWS this step does not exist: the pipeline
# assumes terragrunt-deployer through OIDC. Idempotent.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
ENDPOINT="${AWS_ENDPOINT_URL:-http://localhost:4566}"
mkdir -p "$ROOT/.local/creds"; chmod 700 "$ROOT/.local"

accounts="$(sed -n '/accounts = {/,/}/p' "$ROOT/infra-live/org.hcl" | grep -oE '^[[:space:]]*[a-z-]+[[:space:]]*=[[:space:]]*"[0-9]{12}"' | tr -d ' "')"
for pair in $accounts; do
  name="${pair%%=*}"; id="${pair##*=}"; out="$ROOT/.local/creds/$name.json"
  aws_root() { AWS_ACCESS_KEY_ID="$id" AWS_SECRET_ACCESS_KEY=bootstrap AWS_DEFAULT_REGION=us-east-1 AWS_PAGER="" aws --endpoint-url "$ENDPOINT" "$@"; }
  bucket="cjf-tfstate-${id}-us-east-1"
  if ! aws_root s3api head-bucket --bucket "$bucket" >/dev/null 2>&1; then
    aws_root s3api create-bucket --bucket "$bucket" >/dev/null
    aws_root s3api put-bucket-versioning --bucket "$bucket" --versioning-configuration Status=Enabled
    aws_root s3api put-bucket-encryption --bucket "$bucket" --server-side-encryption-configuration \
      '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"aws:kms"},"BucketKeyEnabled":true}]}'
    aws_root s3api put-public-access-block --bucket "$bucket" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    echo "[$name] created state bucket $bucket"
  fi
  if [ -s "$out" ] && AWS_ACCESS_KEY_ID="$(jq -r .access_key_id "$out")" AWS_SECRET_ACCESS_KEY="$(jq -r .secret_access_key "$out")" \
       AWS_DEFAULT_REGION=us-east-1 aws --endpoint-url "$ENDPOINT" sts get-caller-identity >/dev/null 2>&1 \
     && aws_root iam get-user --user-name terragrunt-deployer >/dev/null 2>&1; then
    echo "[$name] deployer key already valid"; continue
  fi
  aws_root iam create-user --user-name terragrunt-deployer >/dev/null 2>&1 || true
  aws_root iam attach-user-policy --user-name terragrunt-deployer --policy-arn arn:aws:iam::aws:policy/AdministratorAccess >/dev/null 2>&1 || true
  aws_root iam create-access-key --user-name terragrunt-deployer \
    --query '{access_key_id:AccessKey.AccessKeyId,secret_access_key:AccessKey.SecretAccessKey}' --output json >"$out"
  chmod 600 "$out"
  echo "[$name] minted deployer key for account $id"
done
