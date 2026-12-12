#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

if [[ ! -f .venv/share/jupyter/kernels/prism-ai/kernel.json ]]; then
    printf '%s\n' "Run scripts/setup_analysis.sh to install and register the PRISM-AI kernel." >&2
    exit 1
fi

exec ./.venv/bin/python -m jupyterlab --no-browser --ip=127.0.0.1 "--ServerApp.root_dir=$PRISM_ROOT"
