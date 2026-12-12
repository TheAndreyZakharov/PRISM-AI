"""Run resumable classical-model studies on the full development partitions."""

import argparse
import fcntl
import json
import os
import tempfile
from hashlib import sha256
from itertools import product
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import optuna

from ml.artifact_io import atomic_json, digest
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.training.baselines import measure
from ml.training.events import emit

SEARCH = ROOT / "data/config/classical_search_v1.yml"


def _atomic_artifact(path: Path, write) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".partial-", delete=False
    ) as handle:
        temporary = Path(handle.name)
        write(handle)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def build_estimator(name: str, binary: bool, seed: int, threads: int, parameters: dict):
    match name:
        case "random_forest":
            from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

            factory = RandomForestClassifier if binary else RandomForestRegressor
            return factory(n_jobs=threads, random_state=seed, **parameters)
        case "xgboost":
            from xgboost import XGBClassifier, XGBRegressor

            factory = XGBClassifier if binary else XGBRegressor
            return factory(
                n_jobs=threads, random_state=seed, tree_method="hist", **parameters
            )
        case "lightgbm":
            from lightgbm import LGBMClassifier, LGBMRegressor

            factory = LGBMClassifier if binary else LGBMRegressor
            return factory(
                n_jobs=threads,
                random_state=seed,
                verbosity=-1,
                deterministic=True,
                force_col_wise=True,
                **parameters,
            )
        case "catboost":
            from catboost import CatBoostClassifier, CatBoostRegressor

            factory = CatBoostClassifier if binary else CatBoostRegressor
            return factory(
                thread_count=threads,
                random_seed=seed,
                verbose=False,
                allow_writing_files=False,
                **parameters,
            )
        case _:
            raise ValueError(f"Unknown classical comparison family {name!r}.")


def _predict(estimator, inputs: np.ndarray, binary: bool) -> np.ndarray:
    if binary:
        return estimator.predict_proba(inputs)[:, list(estimator.classes_).index(1)]
    return np.clip(estimator.predict(inputs), 0.0, 1.0)


def _schedule(spaces: dict, count: int, seed: int, key: str) -> list[dict]:
    names = list(spaces)
    combinations = list(product(*(spaces[name] for name in names)))
    if len(combinations) < count:
        raise ValueError("The frozen grid has fewer points than the required trials.")
    salt = int.from_bytes(sha256(key.encode()).digest()[:8], "big")
    rng = np.random.default_rng(np.random.SeedSequence([seed, salt]))
    indices = rng.choice(len(combinations), count, replace=False)
    return [dict(zip(names, combinations[index], strict=True)) for index in indices]


def _schedule_study(study, candidates: list[dict]) -> None:
    state = optuna.trial.TrialState
    active = set()
    for trial in study.get_trials(deepcopy=False):
        index = trial.user_attrs.get("schedule_index")
        if index is None or not 0 <= index < len(candidates):
            raise ValueError("Unexpected Optuna trial in the fixed schedule.")
        if trial.state == state.RUNNING:
            study.tell(trial.number, state=state.FAIL)
        elif trial.state in {state.WAITING, state.COMPLETE}:
            if index in active:
                raise ValueError("A scheduled trial appeared twice.")
            active.add(index)
    for index, params in enumerate(candidates):
        if index not in active:
            study.enqueue_trial(params, user_attrs={"schedule_index": index})


def _measurements(inputs: Path, stage: str, target: str):
    train, metadata = load_stage(inputs, "train", stage)
    valid, validation_metadata = load_stage(inputs, "validation_select", stage)
    if (
        metadata["category_sizes"] != validation_metadata["category_sizes"]
        or metadata["target_columns"] != validation_metadata["target_columns"]
    ):
        raise ValueError("The full comparison folds have different feature schemas.")
    index = metadata["target_columns"].index(target)
    sizes = metadata["category_sizes"]
    return (
        tabular_matrix(train, sizes),
        train["potential"][:, index],
        tabular_matrix(valid, sizes),
        valid["potential"][:, index],
        valid["role_family"],
    )


def _run(
    data: Path,
    output: Path,
    stage: str,
    target: str,
    family: str,
    stop_after: int | None,
) -> None:
    protocol, search = read_yaml(PROTOCOL_FILE), read_yaml(SEARCH)
    rule = protocol["application_targets"][target]
    if (
        stage not in protocol["checkpoints"]
        or family not in protocol["comparison"]["classical"]
    ):
        raise ValueError("The requested task is outside the frozen model comparison.")
    binary = rule["kind"] == "binary"
    train, y_train, validation, y_valid, roles = _measurements(data, stage, target)
    threads = search["threads_per_fit"]
    seed = protocol["seeds"][0]
    task = f"{stage}/{target}/{family}"
    required = protocol["comparison"]["classical_trials_per_family_and_task"]
    candidates = _schedule(search[family], required, seed, task)
    inputs = {
        "task": task,
        "stage_data_sha256": digest(data / "manifest.json"),
        "protocol_sha256": digest(PROTOCOL_FILE),
        "search_sha256": digest(SEARCH),
        "training_code_sha256": digest(Path(__file__)),
        "train_rows": len(train),
        "validation_rows": len(validation),
    }
    receipt = output / "inputs.json"
    if receipt.exists():
        if json.loads(receipt.read_text(encoding="utf-8")) != inputs:
            raise ValueError(
                "The local study cannot resume with altered input data or settings."
            )
    else:
        atomic_json(receipt, inputs)
    study = optuna.create_study(
        study_name=task,
        direction="minimize",
        storage=f"sqlite:///{output / 'optuna.sqlite3'}",
        load_if_exists=True,
    )
    _schedule_study(study, candidates)

    def objective(trial):
        options = {
            name: trial.suggest_categorical(name, values)
            for name, values in search[family].items()
        }
        estimator = build_estimator(family, binary, seed, threads, options)
        start = perf_counter()
        estimator.fit(train, y_train)
        prediction = _predict(estimator, validation, binary)
        metrics = measure(rule["kind"], y_valid, prediction)
        trial.set_user_attr("metrics", metrics)
        trial.set_user_attr("seconds", perf_counter() - start)
        return metrics[rule["primary"]]

    complete = optuna.trial.TrialState.COMPLETE
    completed = len(study.get_trials(states=(complete,), deepcopy=False))
    pending = required - completed
    emit(
        "Optuna",
        completed,
        required,
        train_rows=len(train),
        validation_rows=len(validation),
    )

    def report_trial(study, trial):
        nonlocal completed
        if trial.state == complete:
            completed += 1
            emit(
                "Optuna",
                completed,
                required,
                seconds=trial.user_attrs["seconds"],
                metric=rule["primary"],
                value=trial.value,
                best=study.best_value,
            )

    if pending:
        study.optimize(
            objective,
            n_trials=min(pending, stop_after or pending),
            callbacks=[report_trial],
        )
    trials = study.get_trials(states=(complete,), deepcopy=False)
    print(f"{task}: {len(trials)}/{required} scheduled trials checked.", flush=True)
    if len(trials) != required:
        return
    selection = study.best_trial
    refit = []
    emit("Refit", 0, len(protocol["seeds"]))
    for chosen_seed in protocol["seeds"]:
        refit_start = perf_counter()
        estimator = build_estimator(
            family, binary, chosen_seed, threads, selection.params
        )
        estimator.fit(train, y_train)
        prediction = _predict(estimator, validation, binary)
        artifact = output / f"seed-{chosen_seed}.joblib"
        _atomic_artifact(
            artifact, lambda handle: joblib.dump(estimator, handle, compress=3)
        )
        predictions = output / f"seed-{chosen_seed}-validation.npy"
        _atomic_artifact(
            predictions, lambda handle: np.save(handle, prediction, allow_pickle=False)
        )
        refit.append(
            {
                "seed": chosen_seed,
                "artifact_sha256": digest(artifact),
                "validation_predictions_sha256": digest(predictions),
                "metrics": measure(rule["kind"], y_valid, prediction),
                "by_role": {
                    str(role.decode("ascii")): measure(
                        rule["kind"], y_valid[roles == role], prediction[roles == role]
                    )
                    for role in np.unique(roles)
                },
            }
        )
        emit(
            "Refit",
            len(refit),
            len(protocol["seeds"]),
            seed=chosen_seed,
            seconds=perf_counter() - refit_start,
        )
    atomic_json(
        output / "manifest.json",
        {
            **inputs,
            "best_parameters": selection.params,
            "best_objective": selection.value,
            "trials": [
                {
                    "index": trial.user_attrs["schedule_index"],
                    "objective": trial.value,
                    "parameters": trial.params,
                    "seconds": trial.user_attrs["seconds"],
                }
                for trial in trials
            ],
            "refits": refit,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--family", required=True)
    parser.add_argument("--stop-after", type=int)
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    if any(
        not path.is_relative_to(ROOT / ".local" / "d3") for path in (data, output)
    ) or (args.stop_after is not None and args.stop_after < 1):
        raise SystemExit("Use local D3 paths and a positive optional trial budget.")
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a") as guard:
        fcntl.flock(guard.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (output / "manifest.json").exists():
            raise SystemExit("This classical study is complete.")
        _run(data, output, args.stage, args.target, args.family, args.stop_after)


if __name__ == "__main__":
    main()
