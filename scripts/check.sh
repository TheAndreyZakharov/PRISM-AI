#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

scripts/check_env.sh
for script in scripts/*.sh; do
    /bin/bash -n "$script"
done
uv lock --check
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m pytest
npm run lint
npm run format:check
npm run contracts:check
npm run build --workspace @prism-ai/desktop
cargo fmt --all --check
cargo clippy --locked --workspace --all-targets -- -D warnings
git ls-files --cached --others --exclude-standard -z |
    xargs -0 .venv/bin/detect-secrets-hook
