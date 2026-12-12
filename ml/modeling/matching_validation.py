"""Compare TF-IDF/SVM and local E5 on the engineering skill evidence corpus."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    roc_auc_score,
)
from sklearn.svm import LinearSVC

from ml.data_generation.engineering_profiles import (
    ROOT,
    SKILL_CONFIG,
    load_role_profiles,
    read_yaml,
)
from ml.data_generation.generator_evidence import digest, write_json
from ml.text.embeddings import CONFIG, LocalTextEncoder

CORPUS = ROOT / "data/corpus/engineering/v1"


def _group(index: dict, split: str, roles: dict, terms: dict):
    path = CORPUS / split / "expectations.jsonl"
    expected = index[f"{split}/expectations.jsonl"]
    if digest(path) != expected:
        raise ValueError(f"Engineering evidence changed in {split}.")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    result = {
        "target": [],
        "query": [],
        "passage": [],
        "family": [],
        "evidence_class": [],
    }
    for row in rows:
        role = roles[row["profile_id"]]
        skill = terms[row["required_skill"]]
        if role.partition != split or row["partition"] != split:
            raise ValueError(
                "A matching case moved across the engineering corpus boundary."
            )
        result["target"].append(int(row["expected_required_skill_confirmed"]))
        result["query"].append(
            f"{role.title}. Требуется {skill['name']}. {skill['applies_if']}"
        )
        result["passage"].append(row["evidence_excerpt"])
        for key in ("family", "evidence_class"):
            result[key].append(row[key])
    return result


def _sparse_pairs(vectorizer, group):
    query = vectorizer.transform(group["query"])
    passages = vectorizer.transform(group["passage"])
    return hstack([query, passages, query.multiply(passages)], format="csr")


def _threshold(labels: list[int], scores: np.ndarray) -> float:
    candidates = np.r_[np.nextafter(scores.min(), -np.inf), np.unique(scores)]
    return float(
        max(
            candidates,
            key=lambda threshold: balanced_accuracy_score(labels, scores >= threshold),
        )
    )


def _result(group, scores, threshold):
    labels = np.asarray(group["target"])
    positive = scores >= threshold
    evidence = np.asarray(group["evidence_class"])
    families = np.asarray(group["family"])
    return {
        "examples": len(labels),
        "positive": int(labels.sum()),
        "roc_auc": float(roc_auc_score(labels, scores)),
        "average_precision": float(average_precision_score(labels, scores)),
        "balanced_accuracy": float(balanced_accuracy_score(labels, positive)),
        "threshold": threshold,
        "by_family": {
            name: {
                "n": int((families == name).sum()),
                "balanced_accuracy": float(
                    balanced_accuracy_score(
                        labels[families == name], positive[families == name]
                    )
                ),
            }
            for name in sorted(set(families))
        },
        "by_evidence_class": {
            name: {
                "n": int((evidence == name).sum()),
                "classified_confirmed": int(positive[evidence == name].sum()),
            }
            for name in sorted(set(evidence))
        },
    }


def run(device: str) -> dict:
    source = CORPUS / "manifest.json"
    corpus = json.loads(source.read_text(encoding="utf-8"))
    metadata = {entry["file"]: entry["sha256"] for entry in corpus["lists"]}
    roles = {item.id: item for item in load_role_profiles()}
    terms = read_yaml(SKILL_CONFIG)["terms"]
    development = _group(metadata, "development", roles, terms)
    vectorizer = TfidfVectorizer(
        analyzer="char", ngram_range=(3, 5), min_df=2, sublinear_tf=True
    )
    vectorizer.fit(development["query"] + development["passage"])
    svm = LinearSVC(random_state=20261030)
    svm.fit(_sparse_pairs(vectorizer, development), development["target"])
    encoder = LocalTextEncoder(read_yaml(CONFIG), device)
    encoder.torch.set_num_threads(2)

    def scores(group):
        vacancy = encoder.encode(group["query"], "vacancy")
        resume = encoder.encode(group["passage"], "resume")
        return np.sum(vacancy * resume, axis=1)

    development_cosine = scores(development)
    cutoff = _threshold(development["target"], development_cosine)
    holdout = _group(metadata, "holdout", roles, terms)
    holdout_cosine = scores(holdout)
    return {
        "benchmark": "explicit_professional_skill_evidence",
        "source_corpus_sha256": digest(source),
        "encoder_config_sha256": digest(CONFIG),
        "device": device,
        "tfidf_linear_svm": {
            "features": len(vectorizer.vocabulary_),
            "development": _result(
                development,
                svm.decision_function(_sparse_pairs(vectorizer, development)),
                0.0,
            ),
            "holdout": _result(
                holdout, svm.decision_function(_sparse_pairs(vectorizer, holdout)), 0.0
            ),
        },
        "multilingual_e5": {
            "development": _result(development, development_cosine, cutoff),
            "holdout": _result(holdout, holdout_cosine, cutoff),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / ".local" / "d3") or output.exists():
        raise SystemExit("Use a new matching report path under .local/d3.")
    result = run(args.device)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, result)


if __name__ == "__main__":
    main()
