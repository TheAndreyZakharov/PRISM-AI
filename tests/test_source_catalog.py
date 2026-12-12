import pytest
from pydantic import ValidationError

from ml.data_generation.source_catalog import SourceCatalog, load_source_catalog


def test_source_catalog_covers_the_plan() -> None:
    catalog = load_source_catalog()
    numbered = sorted(
        source.plan_source
        for source in catalog.sources
        if isinstance(source.plan_source, int)
    )
    assert numbered == list(range(1, 9))
    assert {
        "ashby-recops-2026",
        "hh-market",
        "esco-en",
        "onet",
        "ok-016-2025",
        "skillspan",
        "djinni-study",
        "huebner-v13",
        "faircvtest",
    } <= {source.id for source in catalog.sources}

    kaggle = [
        source
        for source in catalog.sources
        if source.acquisition["method"] == "kaggle_public_zip"
    ]
    assert len(kaggle) == 6
    assert all(
        source.access_status in {"metadata_verified", "acquired"}
        and source.version.startswith("v")
        and source.version_published_at
        and source.expected_size["publisher_bytes"] > 0
        for source in kaggle
    )


def test_duplicate_source_ids_are_rejected() -> None:
    source = load_source_catalog().sources[0]
    with pytest.raises(ValidationError, match="Source IDs must be unique"):
        SourceCatalog(schema_version=1, sources=[source, source])
