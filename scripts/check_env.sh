#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

[[ "$(uname -m)" == arm64 && "$(sw_vers -productVersion | cut -d. -f1)" -ge 13 ]] ||
    fail "Use native Apple Silicon and macOS 13 or later."
xcode-select -p >/dev/null && xcrun --sdk macosx --find clang >/dev/null ||
    fail "Install Xcode and select its active developer directory with xcode-select."
command -v node >/dev/null && command -v npm >/dev/null ||
    fail "Install Node.js and npm at the versions recorded in .node-version and package.json."
[[ "$(node -p 'process.versions.node')" == "$(cat .node-version)" && "$(node -p 'process.arch')" == arm64 ]] ||
    fail "Use native arm64 Node.js $(cat .node-version)."
npm_version="$(node -p "require('./package.json').engines.npm")"
[[ "$(npm --version)" == "$npm_version" ]] || fail "Use npm $npm_version."
command -v uv >/dev/null || fail "Install uv to provision the project's Python environment."
command -v rustup >/dev/null || fail "Install rustup to provision the pinned Rust toolchain."
git lfs version >/dev/null || fail "Install Git LFS."
if [[ "${1:-}" == --prerequisites ]]; then
    exit 0
fi

[[ -x .venv/bin/python ]] || fail "Run scripts/setup_dev.sh to create .venv."
.venv/bin/python -I - <<'PY'
import platform
import sys
from pathlib import Path

root = Path.cwd()
expected = (root / ".python-version").read_text().strip()
if (
    Path(sys.prefix).resolve() != root / ".venv"
    or not Path(sys.base_prefix).resolve().is_relative_to(root / ".local/python")
    or platform.python_version() != expected
    or platform.machine() != "arm64"
):
    raise SystemExit(f"Expected project-local arm64 Python {expected}. Run scripts/setup_dev.sh.")
PY
cargo_path="$(rustup which cargo)" || fail "Run scripts/setup_dev.sh to install the pinned Rust toolchain."
[[ "$cargo_path" == "$RUSTUP_HOME"/toolchains/* ]] ||
    fail "Cargo resolved outside the project Rust toolchain."
[[ "$(rustc -Vv | awk '/^host:/ {print $2}')" == aarch64-apple-darwin ]] ||
    fail "Use native arm64 Rust."
[[ -x node_modules/.bin/vite && -x node_modules/.bin/tauri ]] ||
    fail "Run scripts/setup_dev.sh to install workspace dependencies."
printf '%s\n' "PRISM-AI development environment verified."
