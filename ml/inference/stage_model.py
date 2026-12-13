"""Local inference and feature attribution for a frozen recruitment stage."""

from dataclasses import dataclass

import numpy as np
import torch

from ml.neural.models import build_network, combined_quality


@dataclass(frozen=True)
class Features:
    numeric: torch.Tensor
    missing: torch.Tensor
    categories: torch.Tensor
    text: torch.Tensor

    def tensors(self):
        return self.numeric, self.missing, self.categories, self.text

    def select(self, rows):
        return Features(*(value[rows] for value in self.tensors()))


def pack_features(values: list[dict], state: dict, embeddings: np.ndarray) -> Features:
    numbers, categories = list(state["numeric"]), list(state["categorical"])
    return Features(
        torch.tensor(
            [[row["numeric"][key] for key in numbers] for row in values],
            dtype=torch.float32,
        ),
        torch.tensor(
            [[row["missing"][key] for key in numbers] for row in values],
            dtype=torch.bool,
        ),
        torch.tensor(
            [[row["categorical"][key] for key in categories] for row in values],
            dtype=torch.int64,
        ),
        torch.from_numpy(embeddings),
    )


def new_network(state, embedding_dimension):
    return build_network(
        "multitask_ft_transformer",
        len(state["numeric"]),
        [len(items) + 2 for items in state["categorical"].values()],
        2,
        embedding_dimension,
    ).eval()


def calibrated_scores(logits, calibrators, weights):
    scores = dict(logits)
    for target in ("R12", "A"):
        params = calibrators[target]
        scores[target] = (
            params["slope"] * logits[target] + params["intercept"]
        ).sigmoid()
    scores["Q"] = combined_quality(scores, weights)
    return scores


@torch.inference_mode()
def predict_logits(network, features: Features, batch_size: int = 512):
    groups = {name: [] for name in network.heads}
    for start in range(0, len(features.numeric), batch_size):
        batch = features.select(slice(start, start + batch_size))
        for name, scores in network(*batch.tensors()).items():
            groups[name].append(scores)
    return {name: torch.cat(vectors) for name, vectors in groups.items()}


def unavailable_reason(values: dict) -> str | None:
    if values["categorical"]["vacancy_family"] < 2:
        return "unsupported_role_family"
    has_professional_evidence = bool(values["text"].get("resume_text")) or any(
        not values["missing"][name]
        for name in ("relevant_experience_months", "skill_score", "qualification_score")
    )
    if not has_professional_evidence:
        return "missing_professional_evidence"
    return None


@torch.inference_mode()
def explain(network, features, state, calibrators, weights, *, seed, permutations):
    """Estimate interventional Shapley values of Q against a neutral reference."""
    if len(features.numeric) != 1 or permutations < 1:
        raise ValueError("Explain one snapshot with at least one permutation.")
    numbers = list(state["numeric"])
    categories = list(state["categorical"])
    names = numbers + categories + ["vacancy_text", "resume_text"]
    rng = np.random.default_rng(seed)
    steps = np.stack([rng.permutation(len(names)) for _ in range(permutations)])
    include = np.zeros((permutations, len(names) + 1, len(names)), dtype=bool)
    include[np.arange(permutations)[:, None], 1 + np.arange(len(names)), steps] = True
    include = torch.from_numpy(
        np.logical_or.accumulate(include, axis=1).reshape(-1, len(names))
    )
    numeric_mask, categorical_mask, text_mask = include.split(
        [len(numbers), len(categories), 2], dim=1
    )
    reference = torch.tensor(
        [
            (item["imputed"] - item["center"]) / item["scale"]
            for item in state["numeric"].values()
        ],
        dtype=torch.float32,
    )
    mixed = Features(
        torch.where(numeric_mask, features.numeric, reference),
        torch.where(numeric_mask, features.missing, True),
        torch.where(categorical_mask, features.categories, 0),
        torch.where(text_mask.unsqueeze(-1), features.text, 0.0),
    )
    quality = calibrated_scores(predict_logits(network, mixed), calibrators, weights)[
        "Q"
    ]
    path = quality.numpy().reshape(permutations, len(names) + 1)
    deltas = np.zeros_like(steps, dtype=float)
    np.put_along_axis(deltas, steps, np.diff(path, axis=1), axis=1)
    return {
        "reference_q": float(path[0, 0]),
        "prediction_q": float(path[0, -1]),
        "contributions": dict(zip(names, deltas.mean(axis=0).tolist(), strict=True)),
    }
