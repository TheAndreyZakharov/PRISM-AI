#!/bin/bash
# Run the complete direct quality MLP comparison on the project CPU.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

prism_training_data="${1:-.local/d3/stage-data-v1}"
prism_text_vectors="${2:-.local/d3/e5-cache-v1}"
prism_neural_output="${3:-.local/d3/neural-v1}"
prism_mlp_schedule=$(.venv/bin/python - <<'PY'
from pathlib import Path

import yaml

protocol = yaml.safe_load(Path("data/config/model_protocol_v1.yml").read_text())
for stage in reversed(protocol["checkpoints"]):
    for seed in protocol["seeds"]:
        print(stage, seed)
PY
)

while read -r prism_stage prism_seed; do
    prism_task_dir="$prism_neural_output/potential-$prism_stage-mlp-Q-$prism_seed"
    if [[ -f "$prism_task_dir/manifest.json" ]]; then
        .venv/bin/python - "$prism_task_dir/manifest.json" <<'PY'
import json
import sys
from pathlib import Path

if json.loads(Path(sys.argv[1]).read_text())["device"] != "cpu":
    raise SystemExit(f"The existing MLP result uses another device: {sys.argv[1]}")
PY
        continue
    fi
    /usr/bin/nice -n 10 .venv/bin/python -m ml.modeling.neural_fitting \
        --data "$prism_training_data" --vectors "$prism_text_vectors" --output "$prism_task_dir" \
        --stage "$prism_stage" --family mlp --target Q --seed "$prism_seed" --label-origin potential --device cpu
done <<< "$prism_mlp_schedule"
