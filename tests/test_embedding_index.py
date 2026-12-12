import json

import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")

from ml.data_generation.generator_evidence import digest  # noqa: E402
from ml.modeling.embedding_index import EmbeddingIndex  # noqa: E402


def _cache(folder, second_key="third"):
    parts = {
        "resume-z.npz": (["first", "second"], [[1.0, 2.0], [3.0, 4.0]]),
        "vacancy-a.npz": ([second_key], [[5.0, 6.0]]),
    }
    files = {}
    for name, (keys, values) in parts.items():
        path = folder / name
        np.savez(path, keys=keys, vectors=np.array(values, dtype=np.float32))
        files[name] = {"rows": len(keys), "sha256": digest(path)}
    (folder / "manifest.json").write_text(
        json.dumps({"files": files, "vectors": {"resume": 2, "vacancy": 1}}),
        encoding="utf-8",
    )


def test_embedding_index_keeps_shard_order_and_the_missing_text_row(tmp_path):
    _cache(tmp_path)
    index = EmbeddingIndex(tmp_path, torch.device("cpu"))
    rows = index.locations(np.array([[b"third", b""], [b"first", b"second"]]))
    np.testing.assert_array_equal(rows, [[3, 0], [1, 2]])
    np.testing.assert_array_equal(
        index.vectors.numpy()[rows], [[[5, 6], [0, 0]], [[1, 2], [3, 4]]]
    )


def test_embedding_index_rejects_a_key_repeated_across_shards(tmp_path):
    _cache(tmp_path, second_key="first")
    with pytest.raises(ValueError, match="repeats a text key"):
        EmbeddingIndex(tmp_path, torch.device("cpu"))
