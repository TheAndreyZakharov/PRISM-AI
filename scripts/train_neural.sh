#!/bin/bash
# Run complete neural development comparisons without opening the test fold.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

prism_training_data="${1:-.local/d3/stage-data-v1}"
prism_text_vectors="${2:-.local/d3/e5-cache-v1}"
prism_neural_output="${3:-.local/d3/neural-v1}"
prism_training_device="${4:-mps}"

prism_fit_neural() {
    local prism_stage="$1" prism_family="$2" prism_target="$3" prism_seed="$4" prism_origin="$5"
    local prism_task_dir="$prism_neural_output/$prism_origin-$prism_stage-$prism_family-$prism_target-$prism_seed"
    if [[ -f "$prism_task_dir/manifest.json" ]]; then
        return
    fi
    .venv/bin/python -m ml.modeling.neural_fitting \
        --data "$prism_training_data" --vectors "$prism_text_vectors" --output "$prism_task_dir" \
        --stage "$prism_stage" --family "$prism_family" --target "$prism_target" \
        --seed "$prism_seed" --device "$prism_training_device" --label-origin "$prism_origin"
}

for prism_stage in offer interview assessment screening match; do
    for prism_seed in 20261030 20261031 20261101 20261102 20261103; do
        prism_fit_neural "$prism_stage" multitask_ft_transformer Q "$prism_seed" potential
    done
done
for prism_stage in offer interview assessment screening match; do
    for prism_seed in 20261030 20261031 20261101 20261102 20261103; do
        prism_fit_neural "$prism_stage" multitask_ft_transformer Q "$prism_seed" observed
        for prism_family in mlp ft_transformer; do
            prism_fit_neural "$prism_stage" "$prism_family" Q "$prism_seed" potential
        done
    done
done
