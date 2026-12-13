"""Extract only numeric profile columns from the pinned BiDAlab FairCVdb release.

Offsets below are the data bytes of the two inspected BINBYTES opcodes in the
official archive. The surrounding pickle is never executed or loaded.
"""

import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ml.artifact_io import digest, write_json

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "downloads/faircvtest/research-release/FairCVdb.npy"
OUTPUT = ROOT / ".local/source-staging/faircv-structured-v1"
RECEIPT = ROOT / "reports/evaluation/faircv-structured-v1.json"
CHECKSUM = "sha256:c8e4a17593764b26af05d32064ef240ea0270f78c7f8174009c006c082a5731f"
FIELDS = (
    "occupation",
    "role_suitability",
    "education_attainment",
    "previous_experience",
    "recommendation",
    "availability",
    "language_1",
    "language_2",
    "language_3",
)
PROFILE_BLOCKS = {"train": (379, 19200), "test": (7834041, 4800)}
WIDTH = 51
FORMAT = np.dtype("<f8")


def profiles(path: Path, offset: int, count: int) -> np.ndarray:
    size = count * WIDTH * FORMAT.itemsize
    with path.open("rb") as source:
        source.seek(offset - 5)
        if source.read(5) != b"B" + size.to_bytes(4, "little"):
            raise ValueError(
                "The verified FairCV profile block has an unexpected header."
            )
    return np.memmap(path, dtype=FORMAT, mode="r", offset=offset, shape=(count, WIDTH))


def _csv(path: Path, names: tuple[str, ...], values: np.ndarray) -> None:
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(("profile_index", *names))
        writer.writerows((index, *row) for index, row in enumerate(values.tolist()))


def _profile_report(values, groups):
    if (
        not np.isfinite(values).all()
        or not np.equal(values[:, 0], values[:, 0].astype(int)).all()
        or not ((0 <= values[:, 0]) & (values[:, 0] <= 9)).all()
        or not ((0 <= values[:, 1:]) & (values[:, 1:] <= 1)).all()
        or not np.isin(groups[:, 0], [0, 1, 2, 3]).all()
        or not np.isin(groups[:, 1], [0, 1]).all()
    ):
        raise ValueError("Unexpected FairCV value range.")
    dimensions = ("ethnicity_group", "gender_group")
    return {
        "rows": len(values),
        "groups": {
            dimension: {
                str(int(key)): int(n)
                for key, n in zip(
                    *np.unique(groups[:, col], return_counts=True), strict=True
                )
            }
            for col, dimension in enumerate(dimensions)
        },
        "audit_means": {
            dimension: {
                str(int(key)): np.round(
                    values[groups[:, col] == key, 1:].mean(axis=0), 8
                ).tolist()
                for key in np.unique(groups[:, col])
            }
            for col, dimension in enumerate(dimensions)
        },
    }


def extract(destination: Path) -> dict:
    if SOURCE.stat().st_size != 203041354 or digest(SOURCE) != CHECKSUM:
        raise ValueError("FairCVdb does not match the publisher's Git LFS checksum.")
    folds = {}
    for fold, (offset, count) in PROFILE_BLOCKS.items():
        array = profiles(SOURCE, offset, count)
        values, groups = (
            np.asarray(array[:, 2:11]).copy(),
            np.asarray(array[:, :2]).copy(),
        )
        report = _profile_report(values, groups)
        professional = destination / f"{fold}.csv"
        audit = destination / f"{fold}-audit-groups.csv"
        _csv(professional, FIELDS, values)
        _csv(audit, ("ethnicity_group", "gender_group"), groups.astype(int))
        folds[fold] = report | {
            "professional_table": {
                "file": professional.name,
                "sha256": digest(professional),
            },
            "audit_table": {"file": audit.name, "sha256": digest(audit)},
        }
    return {
        "source": "BiDAlab FairCVdb",
        "source_url": "https://github.com/BiDAlab/FairCVtest",
        "source_pointer_url": "https://raw.githubusercontent.com/BiDAlab/FairCVtest/master/data/FairCVdb.npy",
        "date_obtained": "2026-12-13",
        "source_archive_sha256": CHECKSUM,
        "version": "publisher LFS object",
        "terms": "Publisher repository license notice and citation request.",
        "professional_fields": FIELDS,
        "audit_mean_fields": FIELDS[1:],
        "data_origin": "publisher synthetic profiles with separate audit demographics",
        "label_origin": "no outcomes imported",
        "scope": "Source coverage and descriptive group comparisons only. The export excludes outcome scores, biographies, names, images and embeddings. No training or calibration transfer.",
        "folds": folds,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".faircv-") as workspace:
        staged = Path(workspace) / OUTPUT.name
        staged.mkdir()
        report = json.loads(json.dumps(extract(staged), allow_nan=False))
        if options.check or RECEIPT.exists():
            if json.loads(RECEIPT.read_text(encoding="utf-8")) != report:
                raise ValueError(
                    "The published FairCV receipt differs from the replay."
                )
        else:
            write_json(RECEIPT, report)
        if OUTPUT.exists():
            for table in staged.iterdir():
                if digest(table) != digest(OUTPUT / table.name):
                    raise ValueError(
                        f"The existing FairCV export changed: {table.name}"
                    )
        elif not options.check:
            staged.rename(OUTPUT)
    print("Verified 24,000 structured FairCV profiles across two publisher folds.")


if __name__ == "__main__":
    main()
