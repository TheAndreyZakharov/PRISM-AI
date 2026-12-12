"""Compare source and generated distributions and estimate transfer utility."""

import numpy as np
from scipy.spatial.distance import jensenshannon
from scipy.stats import ks_2samp, norm, wasserstein_distance
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)


def _edges(values, bins):
    middle = np.unique(np.quantile(values, np.linspace(0, 1, bins + 1)))[1:-1]
    return np.r_[-np.inf, middle, np.inf]


def comparison_reference(train, config):
    options = config["evaluation"]
    return {
        "histogram_edges": {
            name: _edges(train[name], 15) for name in config["numeric_columns"]
        },
        "conditional_edges": _edges(
            train[options["conditional_feature"]], options["conditional_bins"]
        ),
        "rare_categories": {
            name: [
                level
                for level, frequency in train[name].value_counts(normalize=True).items()
                if frequency <= options["rare_max_train_frequency"]
            ]
            for name in config["categorical_columns"]
        },
    }


def _interval(success, count, level):
    if count == 0:
        return None
    proportion = success / count
    z = norm.ppf(0.5 + level / 2)
    denominator = 1 + z**2 / count
    center = (proportion + z**2 / (2 * count)) / denominator
    half = z * np.sqrt(proportion * (1 - proportion) / count + z**2 / (4 * count**2))
    return [
        float(max(0.0, center - half / denominator)),
        float(min(1.0, center + half / denominator)),
    ]


def _rates(frame, conditions, target, level):
    rate = {}
    for name, values in conditions.items():
        rate[name] = {}
        for value in np.unique(values):
            observed = frame[target].to_numpy()[values == value]
            count, success = len(observed), int((observed == "1").sum())
            rate[name][str(value)] = {
                "rows": count,
                "hired": success,
                "rate": success / count,
                "interval": _interval(success, count, level),
            }
    return rate


def _correlations(frame, columns, level):
    matrix = frame[columns].corr(method="spearman").to_numpy()
    z = norm.ppf(0.5 + level / 2) / np.sqrt(len(frame) - 3)
    intervals = {}
    for index, first in enumerate(columns):
        for other, second in enumerate(columns[index + 1 :], index + 1):
            value = matrix[index, other]
            if not np.isfinite(value):
                intervals[f"{first} / {second}"] = {"rho": None, "interval": None}
            else:
                transformed = np.arctanh(np.clip(value, -1 + 1e-12, 1 - 1e-12))
                intervals[f"{first} / {second}"] = {
                    "rho": float(value),
                    "interval": np.tanh([transformed - z, transformed + z]).tolist(),
                }
    return intervals


def describe(frame, config, reference):
    options = config["evaluation"]
    numeric, categories = config["numeric_columns"], config["categorical_columns"]
    imputed_skills = frame[options["conditional_feature"]].to_numpy()
    score_bin = np.searchsorted(
        reference["conditional_edges"][1:-1], imputed_skills, side="right"
    )
    conditions = {
        "skills_score_bin": score_bin,
        **{name: frame[name].to_numpy() for name in options["conditioning_categories"]},
    }
    return {
        "rows": len(frame),
        "numeric_histograms": {
            name: np.histogram(frame[name], bins=reference["histogram_edges"][name])[
                0
            ].tolist()
            for name in numeric
        },
        "categorical_counts": {
            name: {
                str(value): int(count)
                for value, count in frame[name].value_counts().items()
            }
            for name in categories
        },
        "missing": {key: int(value) for key, value in frame.isna().sum().items()},
        "conditional_hiring": _rates(
            frame, conditions, config["target"], options["confidence_level"]
        ),
        "spearman": _correlations(frame, numeric, options["confidence_level"]),
    }


def fidelity(source, generated, config, reference):
    numeric, categorical = config["numeric_columns"], config["categorical_columns"]
    distributions = {}
    for name in numeric:
        actual, synth = source[name].dropna(), generated[name].dropna()
        spread = float(actual.quantile(0.75) - actual.quantile(0.25))
        distance = float(wasserstein_distance(actual, synth))
        distributions[name] = {
            "ks": float(ks_2samp(actual, synth).statistic),
            "wasserstein": distance,
            "wasserstein_per_source_iqr": distance / spread if spread else None,
        }
    rare = {}
    for name in categorical:
        a = source[name].value_counts(normalize=True)
        b = generated[name].value_counts(normalize=True)
        labels = a.index.union(b.index)
        distributions[name] = {
            "jensen_shannon_divergence": float(
                jensenshannon(
                    a.reindex(labels, fill_value=0),
                    b.reindex(labels, fill_value=0),
                    base=2,
                )
                ** 2
            )
        }
        for level in reference["rare_categories"][name]:
            freq = float(b.get(level, 0))
            rare[f"{name}={level}"] = {
                "covered": freq > 0,
                "source_fraction": float(a.get(level, 0)),
                "synthetic_fraction": freq,
            }
    return {
        "by_field": distributions,
        "average_ks": float(np.mean([distributions[name]["ks"] for name in numeric])),
        "average_js": float(
            np.mean(
                [
                    distributions[name]["jensen_shannon_divergence"]
                    for name in categorical
                ]
            )
        ),
        "rare_categories": rare,
    }


UTILITY_METRICS = ("roc_auc", "average_precision", "brier", "log_loss")


def predictive_utility(model, source, target):
    features = source.drop(columns=[target])
    positive = list(model.classes_).index("1")
    probability = model.predict_proba(features)[:, positive]
    actual = source[target].eq("1").to_numpy()
    return {
        "roc_auc": float(roc_auc_score(actual, probability)),
        "average_precision": float(average_precision_score(actual, probability)),
        "brier": float(brier_score_loss(actual, probability)),
        "log_loss": float(log_loss(actual, probability)),
    }


def summarize(values: list[float], config: dict) -> dict:
    if not values:
        return {
            "seed_count": 0,
            "mean": None,
            "standard_deviation": None,
            "empirical_seed_bootstrap_interval": None,
        }
    options = config["evaluation"]
    rng = np.random.default_rng(config["sample_selection_seed"])
    bootstrap = rng.choice(values, size=(options["bootstrap_replicates"], len(values)))
    alpha = (1 - options["confidence_level"]) / 2
    return {
        "seed_count": len(values),
        "mean": float(np.mean(values)),
        "standard_deviation": float(np.std(values, ddof=1))
        if len(values) > 1
        else None,
        "empirical_seed_bootstrap_interval": np.quantile(
            bootstrap.mean(axis=1), [alpha, 1 - alpha]
        ).tolist(),
    }
