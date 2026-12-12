#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

uv sync --locked --group analysis --managed-python --python "$(cat .python-version)"
./.venv/bin/python -m ipykernel install --sys-prefix --name prism-ai --display-name "PRISM-AI (.venv)"
