#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

export PYTHONUNBUFFERED=1
/usr/bin/caffeinate -i -w "$$" >/dev/null 2>&1 &
exec .venv/bin/python -m ml.data_generation.build_dashboard "$@"
