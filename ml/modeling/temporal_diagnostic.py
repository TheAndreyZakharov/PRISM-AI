"""Diagnose chronological sensitivity with earlier-only stage transformations."""

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.features.preprocessing import fit_preprocessor
from ml.features.release import (
    DEFAULT_RELEASE,
    development_applications,
    development_snapshots,
)
from ml.features.temporal import temporal_partition
from ml.modeling.stage_data import PROTOCOL_FILE, _label_data, _release_inputs
from ml.training.baselines import fit_baseline, input_matrix, measure, portable_predict


def diagnose() -> dict:
    path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(path.read_text(encoding="utf-8"))
    _release_inputs(release, "train")
    cutoff = datetime.fromisoformat(release["operation_as_of"])
    protocol = read_yaml(PROTOCOL_FILE)
    cohorts = temporal_partition(development_applications(DEFAULT_RELEASE, "train"))
    early, late = set(cohorts["train"]), set(cohorts["validation"])
    earlier, later = defaultdict(list), defaultdict(list)
    discarded_late_stage = defaultdict(int)
    for item in development_snapshots(DEFAULT_RELEASE, "train", cutoff):
        if item.application_id in late:
            later[item.stage].append(item)
        elif item.application_id in early:
            if item.cutoff >= cohorts["cutoff"]:
                discarded_late_stage[item.stage] += 1
            else:
                earlier[item.stage].append(item)
    labels = _label_data(DEFAULT_RELEASE / "train", "training_labels", ["potential_Q"])
    results = {}
    for stage in protocol["checkpoints"]:
        source, evaluation = earlier[stage], later[stage]
        state = fit_preprocessor(stage, source)
        train_matrix = input_matrix(source, state)
        valid_matrix = input_matrix(evaluation, state)
        target = np.asarray(
            [labels[item.application_id]["potential_Q"] for item in source]
        )
        actual = np.asarray(
            [labels[item.application_id]["potential_Q"] for item in evaluation]
        )
        _, baseline = fit_baseline(
            train_matrix, target, "regression", "linear", protocol["baselines"]
        )
        prediction = portable_predict(baseline, valid_matrix)
        results[stage] = {
            "early_train_snapshots": len(source),
            "late_validation_snapshots": len(evaluation),
            "early_application_snapshots_confirmed_after_boundary": discarded_late_stage[
                stage
            ],
            "ridge_potential_Q": measure("regression", actual, prediction),
        }
        print(
            f"{stage}: {len(source)} early and {len(evaluation)} late snapshots.",
            flush=True,
        )
    return {
        "release_sha256": digest(path),
        "source_fold": "train",
        "late_available_from_utc": cohorts["cutoff"].isoformat(),
        "cohorts": {
            key: len(cohorts[key])
            for key in ("train", "validation", "excluded_overlap")
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output.resolve()
    if not output.is_relative_to(ROOT / ".local" / "d3") or output.exists():
        raise SystemExit("Use a new result path under .local/d3 in this project.")
    result = diagnose()
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, result)


if __name__ == "__main__":
    main()
