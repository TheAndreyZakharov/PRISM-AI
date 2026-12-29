import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import release_assets as assets


def test_archive_has_relative_paths_and_hashes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(assets, "ROOT", Path.cwd())
    source = Path("data/test.json")
    source.parent.mkdir()
    source.write_bytes(b"{}")
    target = Path("tiny.zip")
    assets.archive(target, [source])
    assets.verify_zip(target)
    with ZipFile(target) as bundle:
        assert bundle.read("data/test.json") == b"{}"
        assert (
            bundle.read("tiny.sha256").decode()
            == f"{hashlib.sha256(b'{}').hexdigest()}  data/test.json\n"
        )
    data = target.read_bytes()
    assert assets.parts(target, len(data)) == [target]
    pieces = assets.parts(target, 37)
    assert all(p.stat().st_size <= 37 for p in pieces)
    assert b"".join(p.read_bytes() for p in sorted(pieces)) == data


def test_private_paths_and_lfs_stubs_are_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(assets, "ROOT", Path.cwd())
    for name, data in [
        (".env.local", b"private"),
        ("file.pt", b"version https://git-lfs.github.com/spec/v1"),
        ("note.json", b"/Users/test"),
    ]:
        path = Path(name)
        path.write_bytes(data)
        with pytest.raises(ValueError):
            assets.check_source(path)
    Path("model.pt").symlink_to(".env.local")
    with pytest.raises(ValueError):
        assets.check_source(Path("model.pt"))
