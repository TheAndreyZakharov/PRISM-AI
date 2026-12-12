"""Load the frozen development sample for the generator comparison."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, encode, write_json
from ml.data_generation.profile_inputs import (
    SPLIT_RELEASE,
    iter_records,
    verified_inputs,
)

PROTOCOL = ROOT / "data/config/generator_comparison.yml"


def comparison_protocol() -> dict:
    config = read_yaml(PROTOCOL)
    numeric, categorical = config["numeric_columns"], config["categorical_columns"]
    parents = config["fixed_dag_parents"]
    order = list(parents)
    if (
        set(order) != set(numeric + categorical)
        or len(order) != len(numeric + categorical)
        or order[-1] != config["target"]
        or config["target"] not in categorical
    ):
        raise ValueError(
            "The comparison requires an ordered and disjoint feature schema."
        )
    for index, column in enumerate(order):
        if not set(parents[column]) <= set(order[:index]):
            raise ValueError(f"Out-of-order dependency for {column}.")
    if (
        config["source_train_fold"],
        config["source_development_fold"],
        config["source_holdout_fold"],
    ) != ("train", "validation_select", "test"):
        raise ValueError("The three comparison folds must keep their assigned roles.")
    if len(set(config["seeds"])) != 5:
        raise ValueError("The comparison requires five independent seeds.")
    return config


def _source(config: dict):
    release, tables = verified_inputs()
    matches = [
        source for source in release["tables"] if source["id"] == config["source_table"]
    ]
    if (
        len(matches) != 1
        or matches[0]["status"] != "ready"
        or matches[0]["group_counts"]["overlaps"]
    ):
        raise ValueError("A verified source with disjoint folds is required.")
    return matches[0], tables


def _read_frame(config: dict, source: dict, tables: list, fold: str) -> pd.DataFrame:
    columns = list(config["fixed_dag_parents"])
    records = iter_records(ROOT, source, tables, fold)
    frame = pd.DataFrame.from_records(
        {column: record[column] for column in columns} for record in records
    )
    if len(frame) != source["counts"][fold]:
        raise ValueError(f"Wrong number of source rows for {fold}.")
    for column in config["numeric_columns"]:
        frame[column] = pd.to_numeric(frame[column], errors="raise").astype(float)
    for column in config["categorical_columns"]:
        frame[column] = frame[column].str.strip().astype(object)
    if (
        not np.isfinite(frame[config["numeric_columns"]].to_numpy()).all()
        or not frame[config["categorical_columns"]].fillna("").ne("").to_numpy().all()
        or set(frame[config["target"]]) != {"0", "1"}
    ):
        raise ValueError(
            "Nonfinite numerics, missing categories or invalid hiring labels."
        )
    return frame


def development_data(config: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    source, tables = _source(config)
    train_fold = config["source_train_fold"]
    validation_fold = config["source_development_fold"]
    train = _read_frame(config, source, tables, train_fold)
    rng = np.random.default_rng(config["sample_selection_seed"])
    positions = np.sort(rng.choice(len(train), size=config["fit_rows"], replace=False))
    fit = train.iloc[positions].reset_index(drop=True)
    validation = _read_frame(config, source, tables, validation_fold)
    receipt = {
        "protocol": config["version"],
        "protocol_sha256": digest(PROTOCOL),
        "split_manifest_sha256": digest(SPLIT_RELEASE),
        "source_table": source["id"],
        "source_input": source["inputs"][0],
        "source_membership_sha256": source["membership_sha256"],
        "source_temporal_split": source.get("temporal"),
        "fit_population": {
            "fold": train_fold,
            "eligible_rows": len(train),
            "selected_rows": len(fit),
            "selection_seed": config["sample_selection_seed"],
            "positions_sha256": "sha256:"
            + sha256(encode(positions.tolist()).encode()).hexdigest(),
        },
        "validation": {"fold": validation_fold, "rows": len(validation)},
        "holdout": {
            "fold": config["source_holdout_fold"],
            "rows": source["counts"][config["source_holdout_fold"]],
            "opened": False,
        },
        "columns": list(fit.columns),
    }
    return fit, validation, receipt


def holdout_data(config: dict) -> pd.DataFrame:
    source, tables = _source(config)
    return _read_frame(config, source, tables, config["source_holdout_fold"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    path = parser.parse_args().output.resolve()
    if not path.is_relative_to(ROOT) or path.exists():
        raise SystemExit("Use a new comparison receipt path inside the project.")
    _, _, receipt = development_data(comparison_protocol())
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, receipt)
    print(encode(receipt))


if __name__ == "__main__":
    main()
