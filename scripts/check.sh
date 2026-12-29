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
# Notebook outputs encode entire PNGs as a single high-entropy string.
# Match only a standalone PNG value with the PNG signature and IEND trailer.
png_output='^\s*"image/png":\s*"iVBORw0KGgo[A-Za-z0-9+/]+(AElFTkSuQmCC|ASUVORK5CYII=|BJRU5ErkJggg==)",?\s*$'
git ls-files --cached --others --exclude-standard -z |
    xargs -0 .venv/bin/detect-secrets-hook --exclude-lines "$png_output"
