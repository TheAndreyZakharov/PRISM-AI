"""Compare text-only methods on full synthetic resume and vacancy documents."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pyarrow.parquet as pq
import torch
from scipy.sparse import vstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (
    auc,
    average_precision_score,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)
from sklearn.svm import LinearSVC

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.model_charts import ranking_chart
from ml.evaluation.prediction import vacancy_ranking_curve
from ml.features.professional_text import professional_text
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.embedding_index import EmbeddingIndex
from ml.modeling.matrices import load_stage
from ml.modeling.stage_data import PROTOCOL_FILE, _release_inputs
from ml.text.cache import text_key
from ml.text.embeddings import CONFIG as E5_CONFIG

CONFIG = ROOT / "data/config/matching_pairs_v1.yml"
LOCAL = ROOT / ".local/d3"
BLOCK_ROWS = 1024


@dataclass(frozen=True)
class DocumentPairs:
    keys: np.ndarray
    target: np.ndarray
    relevance: np.ndarray
    vacancies: np.ndarray
    families: np.ndarray
    coverage: dict


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _cohort(data: Path, fold: str, config: dict, vocabulary: dict) -> DocumentPairs:
    rows, spec = load_stage(data, fold, config["checkpoint"])
    codes = rows["categorical"][
        :, spec["categorical_features"].index("mandatory_evidence")
    ]
    labels = {value: label for label, value in vocabulary.items()}
    states = np.asarray([labels.get(code, "unknown") for code in codes])
    known = np.isin(states, tuple(config["evidence_relevance"]))
    complete = (rows["text_keys"] != b"").all(axis=1)
    use = known & complete
    selected = states[use]
    coverage = {
        "all_applications": len(states),
        "complete_text_pairs": int(complete.sum()),
        "known_evidence": int(known.sum()),
        "usable_pairs": int(use.sum()),
        "evidence_states": dict(Counter(states.tolist())),
        "missing_resume_text": int((rows["text_keys"][:, 1] == b"").sum()),
        "missing_vacancy_text": int((rows["text_keys"][:, 0] == b"").sum()),
    }
    return DocumentPairs(
        rows["text_keys"][use],
        (selected == config["positive_evidence"]).astype(int),
        np.asarray([config["evidence_relevance"][state] for state in selected]),
        rows["vacancy_id"][use],
        rows["role_family"][use],
        coverage,
    )


def _document_texts(release: dict, fold: str, pairs: DocumentPairs) -> dict[bytes, str]:
    wanted = set(pairs.keys.flat)
    available = {}
    path = DEFAULT_RELEASE / release["files"][fold]["documents"]["path"]
    for batch in pq.ParquetFile(path).iter_batches(columns=["document_type", "text"]):
        for row in batch.to_pylist():
            if text := professional_text(row["text"]):
                key = text_key(row["document_type"], text).encode("ascii")
                if key in wanted:
                    available[key] = text
    if available.keys() != wanted:
        raise ValueError(
            f"Some confirmed text pairs cannot be reconstructed for {fold}."
        )
    return available


def _sparse_overlap(vectorizer, documents: dict[bytes, str], pairs: DocumentPairs):
    ordered = np.asarray(sorted(documents), dtype="S64")
    matrix = vectorizer.transform(documents[key] for key in ordered)
    indices = np.searchsorted(ordered, pairs.keys)
    return vstack(
        [
            matrix[chunk[:, 0]].multiply(matrix[chunk[:, 1]])
            for chunk in np.array_split(
                indices, (len(indices) + BLOCK_ROWS - 1) // BLOCK_ROWS
            )
        ],
        format="csr",
    )


def _embedding_cosines(vectors: Path, *groups: DocumentPairs) -> tuple[np.ndarray, ...]:
    index = EmbeddingIndex(vectors, torch.device("cpu"))
    values = index.vectors.numpy()
    result = []
    for group in groups:
        locations = index.locations(group.keys)
        scores = np.empty(len(locations), dtype=np.float32)
        for start in range(0, len(locations), BLOCK_ROWS):
            indices = locations[start : start + BLOCK_ROWS]
            scores[start : start + len(indices)] = np.einsum(
                "ij,ij->i", values[indices[:, 0]], values[indices[:, 1]]
            )
        result.append(scores)
    return tuple(result)


def _fit_text_scores(release, train, validation, config, seed, destination):
    docs = _document_texts(release, config["training_fold"], train)
    vectorizer = TfidfVectorizer(
        **{**config["tfidf"], "ngram_range": tuple(config["tfidf"]["ngram_range"])}
    )
    vectorizer.fit(docs[key] for key in sorted(docs))
    train_features = _sparse_overlap(vectorizer, docs, train)
    model = LinearSVC(**config["linear_svm"], random_state=seed)
    model.fit(train_features, train.target)
    training = {
        "tfidf_linear_svm": model.decision_function(train_features),
        "tfidf_cosine": np.asarray(train_features.sum(axis=1)).ravel(),
    }
    del train_features, docs
    docs = _document_texts(release, config["evaluation_fold"], validation)
    validation_features = _sparse_overlap(vectorizer, docs, validation)
    selection = {
        "tfidf_linear_svm": model.decision_function(validation_features),
        "tfidf_cosine": np.asarray(validation_features.sum(axis=1)).ravel(),
    }
    path = destination / "tfidf-svm.joblib"
    joblib.dump(
        {
            "encoder": vectorizer,
            "classifier": model,
            "pair_features": "tfidf_coordinate_products",
        },
        path,
        compress=3,
    )
    return (
        training,
        selection,
        {
            "vocabulary_size": len(vectorizer.vocabulary_),
            "solver_iterations": model.n_iter_,
            "artifact_sha256": digest(path),
        },
    )


def _threshold(actual: np.ndarray, scores: np.ndarray) -> float:
    if len(np.unique(actual)) != 2 or not np.isfinite(scores).all():
        raise ValueError("Threshold fitting requires both classes and finite scores.")
    false_positive, true_positive, thresholds = roc_curve(
        actual, scores, drop_intermediate=False
    )
    best = thresholds[np.argmax(true_positive - false_positive)]
    return (
        float(best)
        if np.isfinite(best)
        else float(np.nextafter(float(scores.max()), np.inf))
    )


def _evaluate(
    pairs: DocumentPairs,
    scores: np.ndarray,
    threshold: float,
    selection: np.ndarray,
    cutoffs: list[int],
) -> dict:
    y, p = pairs.target[selection], scores[selection].astype(np.float64)
    count = int(y.sum())
    result = {
        "pairs": len(y),
        "positive": count,
        "negative": len(y) - count,
        "roc_auc": None,
        "average_precision": None,
        "pr_auc": None,
        "balanced_accuracy": None,
        "ranking": vacancy_ranking_curve(
            pairs.relevance[selection], p, pairs.vacancies[selection], cutoffs=cutoffs
        ),
    }
    if 0 < count < len(y):
        positive = p >= threshold
        precision, recall, _ = precision_recall_curve(y, p)
        result.update(
            roc_auc=float(roc_auc_score(y, p)),
            average_precision=float(average_precision_score(y, p)),
            pr_auc=float(auc(recall, precision)),
            balanced_accuracy=float(
                (positive[y == 1].mean() + (~positive[y == 0]).mean()) / 2
            ),
        )
    return result


def run(data: Path, vectors: Path, preprocessors: Path, output: Path) -> dict:
    config = read_yaml(CONFIG)
    protocol = read_yaml(PROTOCOL_FILE)
    release_manifest = DEFAULT_RELEASE / "manifest.json"
    release = _read(release_manifest)
    data_manifest = data / "manifest.json"
    inputs = _read(data_manifest)
    cache = vectors / "manifest.json"
    cache_manifest = _read(cache)
    release_hash = digest(release_manifest)
    if (
        inputs["release_sha256"] != release_hash
        or cache_manifest["manifest_sha256"] != release_hash
        or inputs["preprocessors_sha256"] != digest(preprocessors)
        or cache_manifest["embedding_config_sha256"] != digest(E5_CONFIG)
        or cache_manifest["text_projection_sha256"]
        != digest(ROOT / "ml/features/professional_text.py")
        or inputs["protocol_sha256"] != digest(PROTOCOL_FILE)
    ):
        raise ValueError(
            "Document matching requires the verified synthetic release and D3 inputs."
        )
    train_fold, evaluation_fold = config["training_fold"], config["evaluation_fold"]
    if (train_fold, evaluation_fold) != ("train", "validation_select"):
        raise ValueError("Document matching uses only the development folds.")
    if config["threshold_metric"] != "balanced_accuracy":
        raise ValueError("Document matching fits cutoffs by balanced accuracy.")
    for fold in (train_fold, evaluation_fold):
        _release_inputs(release, fold)
    vocabulary = _read(preprocessors)[config["checkpoint"]]["categorical"][
        "mandatory_evidence"
    ]
    train = _cohort(data, train_fold, config, vocabulary)
    validation = _cohort(data, evaluation_fold, config, vocabulary)
    if len(np.unique(train.target)) != 2 or len(np.unique(validation.target)) != 2:
        raise ValueError(
            "The document comparison requires both resolved evidence classes."
        )
    output.mkdir(parents=True, exist_ok=False)
    train_e5, validation_e5 = _embedding_cosines(vectors, train, validation)
    print("Checked local E5 document scores on both development folds.", flush=True)
    training, selection, lexical = _fit_text_scores(
        release, train, validation, config, protocol["seeds"][0], output
    )
    training["multilingual_e5"], selection["multilingual_e5"] = train_e5, validation_e5
    seen_resumes = np.isin(validation.keys[:, 1], train.keys[:, 1])
    seen_pairs = np.isin(
        np.char.add(validation.keys[:, 0], validation.keys[:, 1]),
        np.char.add(train.keys[:, 0], train.keys[:, 1]),
    )
    all_rows = np.ones(len(validation.target), dtype=bool)
    cutoffs = config["ranking_cutoffs"]
    methods = {}
    for name, scores in selection.items():
        threshold = _threshold(train.target, training[name])
        methods[name] = {
            "training_threshold": threshold,
            "selection": _evaluate(validation, scores, threshold, all_rows, cutoffs),
            "unseen_resume_text": _evaluate(
                validation, scores, threshold, ~seen_resumes, cutoffs
            ),
            "unseen_document_pair": _evaluate(
                validation, scores, threshold, ~seen_pairs, cutoffs
            ),
            "by_family": {
                role.decode("ascii"): _evaluate(
                    validation, scores, threshold, validation.families == role, cutoffs
                )
                for role in np.unique(validation.families)
            },
        }
    result = {
        "version": config["version"],
        "config_sha256": digest(CONFIG),
        "stage_data_sha256": digest(data_manifest),
        "embedding_cache_sha256": digest(cache),
        "release_sha256": release_hash,
        "folds": {train_fold: train.coverage, evaluation_fold: validation.coverage},
        "selection_text_overlap": {
            "repeated_resume_rows": int(seen_resumes.sum()),
            "repeated_exact_pair_rows": int(seen_pairs.sum()),
            "repeated_unique_vacancy_texts": len(
                np.intersect1d(validation.keys[:, 0], train.keys[:, 0])
            ),
        },
        "target": config["evidence_relevance"],
        "tfidf_artifact": lexical,
        "metrics": methods,
    }
    write_json(output / "metrics.json", result)
    ranking_chart(
        output / "ranking.svg",
        {name: result["selection"]["ranking"] for name, result in methods.items()},
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=LOCAL / "stage-data-v1")
    parser.add_argument("--vectors", type=Path, default=LOCAL / "e5-cache-v1")
    parser.add_argument(
        "--preprocessors",
        type=Path,
        default=ROOT / ".local/d1/preprocessing-v1-final/preprocessors.json",
    )
    args = parser.parse_args()
    data, vectors, output, preprocessors = (
        path.resolve()
        for path in (args.data, args.vectors, args.output, args.preprocessors)
    )
    if (
        any(not path.is_relative_to(LOCAL) for path in (data, vectors, output))
        or output.exists()
        or not preprocessors.is_relative_to(ROOT / ".local/d1")
    ):
        raise SystemExit("Use local D1 and D3 inputs and a new D3 output directory.")
    result = run(data, vectors, preprocessors, output)
    print(
        f"Compared {result['folds']['validation_select']['usable_pairs']:,} labeled selection pairs."
    )


if __name__ == "__main__":
    main()
