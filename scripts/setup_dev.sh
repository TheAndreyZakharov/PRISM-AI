#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

scripts/check_env.sh --prerequisites
python_version="$(cat .python-version)"
uv python install "$python_version" --no-bin
# Preserve separately installed, locked analysis tools in the shared project venv.
uv sync --locked --inexact --managed-python --python "$python_version"
npm ci --no-audit --no-fund
# The toolchain file selects the version, components and Apple Silicon target.
rustup show active-toolchain
cargo fetch --locked
scripts/check_env.sh
