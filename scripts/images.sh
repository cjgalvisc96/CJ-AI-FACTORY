#!/usr/bin/env bash
# Builds the factory's images and pushes them to the shared-tooling ECR registry.
# Writes the resulting digests to .local/images.env (consumed by scripts/seed-gitops.sh).
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
PUSH="${CJF_PUSH_REGISTRY:-000000000000.dkr.ecr.us-east-1.localhost:4566}"
out="$ROOT/.local/images.env"; tmp="$(mktemp)"
TAG="$(date -u +%Y%m%d%H%M%S)" # repositories are tag-immutable; deployments use the digest anyway

publish() { # <name> <repository> <build context | image to mirror>
  local name="$1" repo="$2" source="$3" ref="$PUSH/$2:$TAG"
  if [ -d "$source" ]; then docker build -q -t "$ref" "$source" >/dev/null; else docker pull -q "$source" >/dev/null && docker tag "$source" "$ref"; fi
  docker push -q "$ref" >/dev/null
  local digest; digest="$(docker inspect --format '{{index .RepoDigests 0}}' "$ref" | sed 's/.*@//')"
  echo "${name}_DIGEST=$digest" >>"$tmp"; echo "$repo@$digest"
}

publish PLATFORM factory/platform "$ROOT/platform"
publish GUI factory/gui "$ROOT/platform/gui"
publish RUNNER factory/runner "$ROOT/ci/runner"
publish BASE factory/base-python python:3.12-alpine
mv "$tmp" "$out"
