from pathlib import Path
from zipfile import ZipFile

import pytest

from ml.data_generation.source_catalog import load_source_catalog
from ml.data_generation.source_inventory import (
    inspect_artifact,
    safe_members,
    sha256_file,
)


def test_inventory_lists_schema_without_row_contents_and_preserves_raw_file(
    tmp_path: Path,
) -> None:
    source = load_source_catalog().sources[0]
    relative = f"{source.id}/{source.version}/source.zip"
    original = tmp_path / "downloads" / relative
    original.parent.mkdir(parents=True)
    data = 'name,note\nAlice,"two\nlines"\nBob,other\n'
    with ZipFile(original, "w") as archive:
        archive.writestr("fixture.csv", data)
    original_hash = sha256_file(original)
    item = {
        "file": relative,
        "media": "zip-csv",
        "version": source.version,
        "url": "https://example.com/source.zip",
        "obtained_on": "2026-12-12",
    }
    report = inspect_artifact(tmp_path, source, item)
    assert report["sha256"] == f"sha256:{original_hash}"
    table = report["tables"][0]
    assert table["columns"] == ["name", "note"]
    assert table["rows"] == 2
    assert table["width_mismatches"] == 0
    assert "Alice" not in str(report)
    raw = tmp_path / table["file"]
    assert raw.read_text() == data
    assert inspect_artifact(tmp_path, source, item) == report

    raw.write_text("manually changed")
    with pytest.raises(ValueError, match="Existing raw file differs"):
        inspect_artifact(tmp_path, source, item)
    assert raw.read_text() == "manually changed"
    assert sha256_file(original) == original_hash


@pytest.mark.parametrize(
    "member", ["../escaped.csv", "/absolute.csv", "dir\\\\malformed.csv"]
)
def test_unsafe_archive_paths_are_rejected(tmp_path: Path, member: str) -> None:
    artifact = tmp_path / "unsafe.zip"
    with ZipFile(artifact, "w") as archive:
        archive.writestr(member, "a,b\n1,2\n")
    with (
        ZipFile(artifact) as archive,
        pytest.raises(ValueError, match="Unsafe relative path"),
    ):
        safe_members(archive)
