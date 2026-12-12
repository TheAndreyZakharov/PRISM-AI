#!/bin/bash
# Source from project scripts before invoking package managers or build tools.
PRISM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" || return 1
export PRISM_ROOT
export TMPDIR="$PRISM_ROOT/.local/tmp"
export XDG_CACHE_HOME="$PRISM_ROOT/.local/cache"
export UV_CACHE_DIR="$XDG_CACHE_HOME/uv"
export UV_PYTHON_INSTALL_DIR="$PRISM_ROOT/.local/python"
export UV_PROJECT_ENVIRONMENT="$PRISM_ROOT/.venv"
export npm_config_cache="$XDG_CACHE_HOME/npm"
export CARGO_HOME="$XDG_CACHE_HOME/cargo"
export HF_HOME="$XDG_CACHE_HOME/huggingface"
export TORCH_HOME="$XDG_CACHE_HOME/torch"
export JUPYTER_CONFIG_DIR="$PRISM_ROOT/.local/jupyter/config"
export JUPYTER_DATA_DIR="$PRISM_ROOT/.local/jupyter/data"
export JUPYTER_RUNTIME_DIR="$PRISM_ROOT/.local/jupyter/runtime"
export JUPYTERLAB_SETTINGS_DIR="$PRISM_ROOT/.local/jupyter/lab-settings"
export JUPYTERLAB_WORKSPACES_DIR="$PRISM_ROOT/.local/jupyter/lab-workspaces"
export JUPYTER_PREFER_ENV_PATH=1
export IPYTHONDIR="$PRISM_ROOT/.local/jupyter/ipython"
export MPLCONFIGDIR="$XDG_CACHE_HOME/matplotlib"
PRISM_OPENMP_DIR="$PRISM_ROOT/.local/native/openmp"
if [[ -f "$PRISM_OPENMP_DIR/libomp.dylib" ]]; then
    export DYLD_LIBRARY_PATH="$PRISM_OPENMP_DIR${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
fi
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$PRISM_ROOT/.local/jupyter"
export RUSTUP_HOME="$PRISM_ROOT/.local/rustup"
