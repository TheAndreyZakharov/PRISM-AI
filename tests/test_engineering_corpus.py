from collections import defaultdict
from pathlib import Path

import pytest

pytest.importorskip("pymupdf")
pytest.importorskip("docx")

from ml.data_generation.engineering_corpus import (  # noqa: E402
    CLASSES,
    corpus_specs,
    layout_resume,
    normalize,
    read_document,
)
from ml.data_generation.engineering_documents import render_resume  # noqa: E402
from ml.data_generation.engineering_profiles import load_role_profiles  # noqa: E402


def test_role_and_wording_holdouts_cover_the_same_families_and_levels():
    profiles = load_role_profiles()
    rows = corpus_specs(profiles)
    partitions = defaultdict(list)
    for row in rows:
        partitions[row["partition"]].append(row)

    development, holdout = partitions["development"], partitions["holdout"]
    assert len(development) == len(holdout) == 180
    for key in ("profile_id", "layout", "wording_group", "evidence_excerpt"):
        assert {row[key] for row in development}.isdisjoint(row[key] for row in holdout)
    assert {(r["family"], r["level"]) for r in development} == {
        (r["family"], r["level"]) for r in holdout
    }
    for profile in profiles:
        assert {
            r["evidence_class"] for r in rows if r["profile_id"] == profile.id
        } == set(CLASSES)


def test_long_cyrillic_resume_title_survives_pdf_and_scan_has_no_text(tmp_path: Path):
    rows = corpus_specs(load_role_profiles())
    example = next(row for row in rows if row["id"] == "resume-0071")
    title, paragraphs = layout_resume(example)
    assert title == example["fields"]["desired_role"]

    for kind in ("txt", "docx", "pdf", "scan"):
        suffix, payload = render_resume(kind, title, paragraphs, 71)
        path = tmp_path / f"{kind}{suffix}"
        path.write_bytes(payload)
        extracted = read_document(path, kind)
        if kind == "scan":
            assert extracted is None
        else:
            assert title in normalize(extracted)
            assert example["evidence_excerpt"] in normalize(extracted)
