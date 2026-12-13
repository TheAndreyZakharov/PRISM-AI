"""Read verified development snapshots from the immutable synthetic release."""

import os
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as pq

from ml.data_generation.build_dataset import check
from ml.data_generation.engineering_profiles import ROOT
from ml.features.stages import ApplicationEvidence, Row, StageSnapshot, stage_snapshots

DEFAULT_RELEASE = Path(
    os.environ.get("PRISM_DATASET_PATH", ROOT / "data/synthetic/v1")
).resolve()
DEVELOPMENT = ("train", "validation_select", "validation_calibration")


def _rows(folder: Path, table: str, columns: str) -> Iterator[Row]:
    source = pq.ParquetFile(folder / (table + ".parquet"))
    for batch in source.iter_batches(batch_size=32768, columns=columns.split()):
        yield from batch.to_pylist()


def _index(rows, key):
    return {row[key]: row for row in rows}


def _group(rows, key):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)
    return grouped


def verify_release(release: Path = DEFAULT_RELEASE) -> dict:
    manifest = check(release.resolve())
    if manifest["dataset_version"] not in {"synthetic-v1", "synthetic-v2"}:
        raise ValueError("Training requires a supported synthetic release.")
    expected_profile = {
        "synthetic-v1": "release",
        "synthetic-v2": "synthetic-v2",
    }[manifest["dataset_version"]]
    if manifest["population_profile"] != expected_profile:
        raise ValueError("The release profile does not match its dataset version.")
    return manifest


def development_applications(folder: Path, partition: str) -> Iterator[Row]:
    if partition not in DEVELOPMENT:
        raise ValueError("Use a development fold for preprocessing.")
    return _application_rows(folder, partition)


def _application_rows(folder: Path, partition: str) -> Iterator[Row]:
    return _rows(
        folder / partition,
        "applications",
        "application_id candidate_id vacancy_id channel available_at",
    )


def development_evidence(folder: Path, partition: str) -> Iterator[ApplicationEvidence]:
    if partition not in DEVELOPMENT:
        raise ValueError("Use a development fold for preprocessing.")
    return _evidence(folder, partition)


def final_evidence(folder: Path, partition: str) -> Iterator[ApplicationEvidence]:
    if partition != "test":
        raise ValueError("Final evaluation requires the held-out test fold.")
    return _evidence(folder, partition)


def _evidence(folder: Path, partition: str) -> Iterator[ApplicationEvidence]:
    applications = _application_rows(folder, partition)
    scope = folder / partition
    candidates = _index(
        _rows(
            scope,
            "candidates",
            "candidate_id available_at total_experience_months relevant_experience_months",
        ),
        "candidate_id",
    )
    vacancies = _index(
        _rows(
            scope,
            "vacancies",
            "vacancy_id available_at role_family seniority headcount salary_min_minor salary_max_minor salary_currency",
        ),
        "vacancy_id",
    )
    matches = _group(
        _rows(
            scope,
            "match_snapshots",
            "application_id candidate_document_id vacancy_document_id requirement_version cutoff_at available_at skill_score experience_score qualification_score text_score match_score mandatory_evidence",
        ),
        "application_id",
    )
    documents = _index(
        _rows(
            scope,
            "documents",
            "document_id candidate_id vacancy_id document_type text_state text available_at",
        ),
        "document_id",
    )
    events = _group(
        _rows(
            scope,
            "application_events",
            "application_id sequence event_type occurred_at available_at result score score_state",
        ),
        "application_id",
    )
    offers = _group(
        _rows(
            scope,
            "offers",
            "application_id sent_at sent_available_at salary_minor salary_currency",
        ),
        "application_id",
    )
    for applicant in applications:
        app_id = applicant["application_id"]
        snapshots = matches[app_id]
        reference_ids = {
            row[key]
            for row in snapshots
            for key in ("candidate_document_id", "vacancy_document_id")
            if row[key] is not None
        }
        yield ApplicationEvidence(
            applicant,
            candidates[applicant["candidate_id"]],
            vacancies[applicant["vacancy_id"]],
            snapshots,
            tuple(documents[doc_id] for doc_id in sorted(reference_ids)),
            events[app_id],
            offers[app_id],
        )


def development_snapshots(
    folder: Path, partition: str, cutoff: datetime
) -> Iterator[StageSnapshot]:
    for evidence in development_evidence(folder, partition):
        yield from stage_snapshots(evidence, cutoff)
