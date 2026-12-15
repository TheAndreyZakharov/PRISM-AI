"""Fit separate log-space Huber forecasts from vacancy-grain stage snapshots."""

import argparse
import json
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import HuberRegressor, Ridge

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.definitions import Fact
from ml.evaluation.prediction import regression_metrics
from ml.evaluation.recruiting import (
    ApplicationActivity,
    Expense,
    Offer,
    Vacancy,
    vacancy_measures,
)
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_data import PROTOCOL_FILE, _release_inputs


def _rows(split: str, table: str, columns: str, release_path=DEFAULT_RELEASE):
    stream = pq.ParquetFile(release_path / split / f"{table}.parquet")
    for batch in stream.iter_batches(columns=columns.split()):
        yield from batch.to_pylist()


def _fact(row, occurred, confirmed):
    return Fact(row[occurred], row[confirmed]) if row[occurred] is not None else None


def covered_vacancies(
    split: str, *, filled_only: bool = False, release_path=DEFAULT_RELEASE
) -> Iterator[Vacancy]:
    vacancies = {
        row["vacancy_id"]: row
        for row in _rows(
            split,
            "vacancies",
            "vacancy_id role_family seniority opened_at available_at closed_at close_available_at "
            "close_status costs_complete_through costs_coverage_available_at",
            release_path,
        )
        if row["costs_complete_through"] is not None
        and (not filled_only or row["close_status"] == "filled")
    }
    applications = {
        row["application_id"]: row["vacancy_id"]
        for row in _rows(
            split, "applications", "application_id vacancy_id", release_path
        )
        if row["vacancy_id"] in vacancies
    }
    offers = defaultdict(list)
    for row in _rows(
        split,
        "offers",
        "offer_id application_id accepted_at accepted_available_at revoked_at revoked_available_at",
        release_path,
    ):
        if row["application_id"] in applications:
            offers[row["application_id"]].append(
                Offer(
                    row["offer_id"],
                    _fact(row, "accepted_at", "accepted_available_at"),
                    _fact(row, "revoked_at", "revoked_available_at"),
                )
            )
    outcomes = defaultdict(list)
    for row in _rows(
        split,
        "employment_outcomes",
        "application_id start_at start_available_at accepted_offer_id",
        release_path,
    ):
        app_id = row["application_id"]
        if app_id in applications:
            outcomes[applications[app_id]].append(
                ApplicationActivity(
                    application_id=app_id,
                    offers=tuple(offers[app_id]),
                    start=_fact(row, "start_at", "start_available_at"),
                    starting_offer_id=row["accepted_offer_id"],
                )
            )
    expenses = defaultdict(list)
    for row in _rows(
        split,
        "vacancy_cost_events",
        "vacancy_id expense_id amount_minor currency incurred_at available_at",
        release_path,
    ):
        if row["vacancy_id"] in vacancies:
            expenses[row["vacancy_id"]].append(
                Expense(
                    row["expense_id"],
                    row["amount_minor"],
                    row["currency"],
                    Fact(row["incurred_at"], row["available_at"]),
                )
            )
    for identity, row in vacancies.items():
        yield Vacancy(
            identity,
            row["role_family"],
            row["seniority"],
            Fact(row["opened_at"], row["available_at"]),
            _fact(row, "closed_at", "close_available_at"),
            tuple(outcomes[identity]),
            tuple(expenses[identity]),
            _fact(row, "costs_complete_through", "costs_coverage_available_at"),
            split,
        )


def vacancy_targets(
    split: str, operation_as_of: datetime, release_path=DEFAULT_RELEASE
) -> dict:
    targets = {}
    for record in covered_vacancies(
        split, filled_only=True, release_path=release_path
    ):
        summary = vacancy_measures(record, operation_as_of)
        if summary.time_to_fill_days is not None and summary.cost_rub_minor is not None:
            targets[record.vacancy_id.encode("ascii")] = (
                summary.cost_rub_minor / 100,
                summary.time_to_fill_days,
                np.datetime64(
                    summary.first_effective_acceptance.replace(tzinfo=None), "us"
                ),
            )
    return targets


def predict_vacancy_component(parameters: dict, features: np.ndarray) -> np.ndarray:
    log_prediction = (
        np.full(len(features), parameters["constant_log"])
        if "constant_log" in parameters
        else features @ parameters["coefficients"] + parameters["intercept"]
    )
    values = np.maximum(0.0, np.expm1(log_prediction))
    if not np.isfinite(values).all():
        raise ValueError("Vacancy forecasts must be finite in their original units.")
    return values


def _snapshot_rows(data: dict, targets: dict) -> np.ndarray:
    order = np.lexsort((data["application_id"], data["cutoff"]))
    selected = {}
    for index in order:
        vacancy = data["vacancy_id"][index]
        target = targets.get(vacancy)
        if target is not None and data["cutoff"][index] <= target[2]:
            selected.setdefault(vacancy, index)
    return np.array(list(selected.values()), dtype=np.int64)


def _fit(vectors, time_cost, validation, expected, protocol):
    models, measures = {}, {}
    for index, target in enumerate(("cost", "time")):
        y, actual = time_cost[:, index], expected[:, index]
        transformed = np.log1p(y)
        for name, model in (
            ("dummy", DummyRegressor(strategy="median")),
            ("ridge", Ridge(alpha=protocol["baselines"]["regression"]["ridge_alpha"])),
            ("huber", HuberRegressor(max_iter=2000)),
        ):
            model.fit(vectors, transformed)
            forecast = np.maximum(0.0, np.expm1(model.predict(validation)))
            key = f"{target}/{name}"
            measures[key] = regression_metrics(actual.tolist(), forecast.tolist())
            if name == "dummy":
                models[key] = {"constant_log": float(model.constant_.item())}
            else:
                models[key] = {
                    "coefficients": model.coef_.tolist(),
                    "intercept": float(model.intercept_),
                }
    return models, measures


def run(data: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(release_path.read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(release["operation_as_of"])
    protocol = read_yaml(PROTOCOL_FILE)
    all_targets = {}
    for split in ("train", "validation_select"):
        _release_inputs(release, split)
        all_targets[split] = vacancy_targets(split, cutoff)
    reports = {}
    for stage in protocol["checkpoints"]:
        pairs = []
        for split in ("train", "validation_select"):
            matrix, spec = load_stage(data, split, stage)
            selected = _snapshot_rows(matrix, all_targets[split])
            labels = np.asarray(
                [
                    all_targets[split][identity][:2]
                    for identity in matrix["vacancy_id"][selected]
                ]
            )
            pairs.extend(
                (tabular_matrix(matrix, spec["category_sizes"])[selected], labels)
            )
        models, metrics = _fit(*pairs, protocol)
        artifact = destination / f"{stage}.json"
        write_json(
            artifact,
            {"stage": stage, "inverse": "max(expm1(prediction), 0)", "models": models},
        )
        reports[stage] = {
            "train_filled_vacancies": len(pairs[0]),
            "selection_filled_vacancies": len(pairs[2]),
            "metrics": metrics,
            "artifact_sha256": digest(artifact),
        }
        print(
            f"{stage}: trained cost and time on {len(pairs[0])} filled vacancies.",
            flush=True,
        )
    write_json(
        destination / "manifest.json",
        {
            "release_sha256": digest(release_path),
            "stage_matrices_sha256": digest(data / "manifest.json"),
            "grain": "First eligible confirmed stage snapshot per filled vacancy before its effective acceptance",
            "cost_unit": "RUB",
            "time_unit": "local calendar days",
            "target_transform": "log1p",
            "results": reports,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    if any(
        not value.is_relative_to(ROOT / ".local" / "d3") for value in (data, output)
    ):
        raise SystemExit("Use local D3 inputs and outputs.")
    run(data, output)


if __name__ == "__main__":
    main()
