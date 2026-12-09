#!/usr/bin/env bash
# Registers once (state lives in the pod's volume) and then serves jobs.
set -euo pipefail
cd "${RUNNER_HOME:-/data}"
if [ ! -f .runner ]; then
  act_runner register --no-interactive --instance "$GITEA_INSTANCE_URL" --token "$GITEA_RUNNER_REGISTRATION_TOKEN" \
    --name "${RUNNER_NAME:-factory-runner}" --labels "factory:host"
fi
exec act_runner daemon
