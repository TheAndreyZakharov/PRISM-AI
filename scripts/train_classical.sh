#!/bin/bash
# Run the complete classical development grid with one local study at a time.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

prism_training_data="${1:-.local/d3/stage-data-v1}"
prism_classical_output="${2:-.local/d3/classical-v1}"
for prism_stage in offer interview assessment screening match; do
    for prism_target in Q P V R12 A; do
        for prism_family in lightgbm xgboost random_forest catboost; do
            prism_study_dir="$prism_classical_output/$prism_stage-$prism_target-$prism_family"
            if [[ -f "$prism_study_dir/manifest.json" ]]; then
                continue
            fi
            .venv/bin/python -m ml.modeling.classical \
                --data "$prism_training_data" --stage "$prism_stage" --target "$prism_target" \
                --family "$prism_family" --output "$prism_study_dir"
        done
    done
done
