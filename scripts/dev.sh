#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

unset PRISM_CLOUDFLARE_ENV_FILE
if [[ $# -ne 0 ]]; then
    if [[ $# -ne 1 || "$1" != "--cloudflare-env" ]]; then
        printf 'Usage: bash scripts/dev.sh [--cloudflare-env]\n' >&2
        exit 2
    fi
    if ! git check-ignore -q -- .env.local || [[ ! -f .env.local || -L .env.local ]]; then
        printf 'Create an ignored .env.local file in the repository before importing Cloudflare settings.\n' >&2
        exit 2
    fi
    chmod 600 .env.local
    export PRISM_CLOUDFLARE_ENV_FILE="$PRISM_ROOT/.env.local"
fi

scripts/check_env.sh
exec .venv/bin/python -m scripts.dev_runner
