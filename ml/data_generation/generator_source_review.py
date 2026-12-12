"""Recompute the source summaries used to approve generator evidence."""

import json
import re
from collections import Counter
from html import unescape
from math import isfinite
from typing import Any

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    balanced_accuracy_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.data_generation.engineering_profiles import ROLE_CONFIG, read_yaml
from ml.data_generation.profile_inputs import ROOT, iter_records, verified_inputs
from ml.data_generation.source_inventory import INVENTORY, inside, sha256_file

EXPERIENCE_SOURCE = "resume-screening-200k"
EXPERIENCE_FIELD = "experience_years"
PROFILE = ROOT / "reports/datasets/hrmd-recruitment/b4-v4/hrmd/profile.json"
PROBES = {
    "screening-200k": (
        "hired",
        "1",
        ("experience_years", "skills_score", "soft_skills_score"),
        False,
    ),
    "fair-selection": (
        "Hiring_Decision",
        "1",
        (
            "Experience_Years",
            "Skill_Score",
            "Aptitude_Test_Score",
            "Technical_Test_Score",
            "Communication_Score",
            "Interview_Score",
        ),
        False,
    ),
    "pipeline": ("decision", "select", ("Resume", "Job_Description"), True),
}


def _fingerprint(path):
    return "sha256:" + sha256_file(path)


def number(value: Any) -> float:
    if value is None or str(value).strip() == "":
        return np.nan
    result = float(value)
    return result if isfinite(result) else np.nan


def _binary_data(rows, target, positive, columns, lengths):
    if lengths:
        features = [
            [len(str(row[c]).split()) if row[c] else np.nan for c in columns]
            for row in rows
        ]
    else:
        features = [[number(row[c]) for c in columns] for row in rows]
    values = [str(row[target]).strip().casefold() for row in rows]
    if not set(values) <= ({"select", "reject"} if lengths else {"0", "1"}):
        raise ValueError(f"Unexpected source binary label for {target}.")
    return np.asarray(features, dtype=float), np.asarray(
        [v == positive for v in values], dtype=int
    )


def source_calibration(
    calibration_y, calibration_logits, validation_logits, train_y, minimum
):
    counts = np.bincount(calibration_y, minlength=2)
    if min(counts) >= minimum:
        fit = IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip")
        predicted = fit.fit(calibration_logits, calibration_y).predict(
            validation_logits
        )
        return "isotonic", predicted
    if min(counts) > 0:
        fit = LogisticRegression(random_state=20261030)
        predicted = fit.fit(calibration_logits[:, None], calibration_y).predict_proba(
            validation_logits[:, None]
        )[:, 1]
        return "platt", predicted
    rate = (float(train_y.sum()) + 1) / (len(train_y) + 2)
    return "train_profile_backoff", np.full(len(validation_logits), rate)


def _classification_metrics(target, p):
    return {
        "balanced_accuracy": float(balanced_accuracy_score(target, p >= 0.5)),
        "roc_auc": float(roc_auc_score(target, p)),
        "brier": float(brier_score_loss(target, p)),
        "log_loss": float(log_loss(target, np.clip(p, 1e-8, 1 - 1e-8))),
    }


def binary_probe(table_id, records, minimum):
    target, positive, columns, lengths = PROBES[table_id]
    train_x, train_y = _binary_data(
        records("train"), target, positive, columns, lengths
    )
    cal_x, cal_y = _binary_data(
        records("validation_calibration"), target, positive, columns, lengths
    )
    val_x, val_y = _binary_data(
        records("validation_select"), target, positive, columns, lengths
    )
    model = make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        LogisticRegression(max_iter=400, random_state=20261030),
    )
    model.fit(train_x, train_y)
    mode, probabilities = source_calibration(
        cal_y,
        model.decision_function(cal_x),
        model.decision_function(val_x),
        train_y,
        minimum,
    )
    return {
        "label": target,
        "features": list(columns),
        "feature_transform": "word_counts" if lengths else "median_and_standard_scale",
        "fit_fold": "train",
        "calibration_fold": "validation_calibration",
        "assessment_fold": "validation_select",
        "train_n": len(train_y),
        "calibration_negative": int((cal_y == 0).sum()),
        "calibration_positive": int(cal_y.sum()),
        "assessment_n": len(val_y),
        "calibration_method": mode,
        "baseline": _classification_metrics(val_y, np.full(len(val_y), train_y.mean())),
        "raw": _classification_metrics(val_y, model.predict_proba(val_x)[:, 1]),
        "calibrated": _classification_metrics(val_y, probabilities),
        "generator_use": "diagnostic_only",
        "restriction": "The source outcome has no verified equivalent application-stage denominator in the generator.",
    }


def experience_histogram(records):
    counts = Counter()
    omitted = 0
    for row in records:
        years = number(row[EXPERIENCE_FIELD])
        if not isfinite(years) or years < 0:
            omitted += 1
        else:
            counts[int(np.floor(12 * years + 0.5))] += 1
    role_levels = read_yaml(ROLE_CONFIG)["experience"]
    result = {}
    for level in ("associate", "specialist", "senior"):
        lo = role_levels[level]["min_months"]
        hi = role_levels[level]["max_months"]
        histogram = [
            [month, counts[month]] for month in range(lo, hi + 1) if counts[month]
        ]
        result[level] = {
            "n": sum(n for _, n in histogram),
            "histogram": histogram,
            "range_months": [lo, hi],
        }
    return {
        "source_id": EXPERIENCE_SOURCE,
        "table": "screening-200k",
        "field": EXPERIENCE_FIELD,
        "fold": "train",
        "unit": "months",
        "n": counts.total(),
        "invalid": omitted,
        "above_configured_bands": counts.total()
        - sum(band["n"] for band in result.values()),
        "bands": result,
    }


def hrmd_review(rows):
    counts = Counter()
    for row in rows:
        interviews = int(row["Interviews Conducted"])
        offers = int(row["Offers Made"])
        accepted = int(row["Offers Accepted"])
        counts.update(
            {
                "rows": 1,
                "interviews": interviews,
                "offers": offers,
                "accepted": accepted,
                "nested_count_violations": not 0 <= accepted <= offers <= interviews,
                "accepted_missing_or_zero": accepted <= 0,
                "hire_date_present": bool(row["Hire Date"]),
                "join_date_present": bool(row["Join Date"]),
            }
        )
    x = json.loads(PROFILE.read_text(encoding="utf-8"))
    metrics = {}
    for key in (
        "source_posting_to_hire_days",
        "source_hire_to_join_days",
        "Recruitment Cost",
    ):
        data = x["numeric"][key]
        metrics[key] = {
            "n": data["count"],
            "median": data["percentiles"]["50"],
            "median_interval_95": data["median_interval_95"],
            "quantiles": data["percentiles"],
        }
    return {
        "source_id": "hrmd-recruitment",
        "fold": "train",
        "stats": metrics,
        "counts": dict(counts),
        "restriction": "Selected successful records with dates. Cost currency and the primary unit are unresolved.",
    }


def ashby_review():
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    entry = next(
        x for x in inventory["artifacts"] if x["source_id"] == "ashby-recops-2026"
    )
    path = inside(ROOT, entry["file"])
    if _fingerprint(path) != entry["sha256"]:
        raise ValueError("The pinned Ashby report has changed.")
    body = unescape(path.read_text(encoding="utf-8"))
    endpoint = "the time from when a job was opened to when the first hire was made"
    if endpoint not in body:
        raise ValueError(
            "The publisher's first-fill definition is missing from the pinned report."
        )
    seniority = re.search(
        r'alt="Bar chart of median days to first fill by seniority: (\d+) days for junior roles, (\d+) for mid-level, and (\d+) for senior roles"',
        body,
    )
    role_type = re.search(
        r'alt="Bar chart showing technical jobs take a median (\d+) days to first fill compared to (\d+) days for business roles"',
        body,
    )
    if not seniority or not role_type:
        raise ValueError("The pinned first-fill chart data are unavailable.")
    return {
        "source_id": "ashby-recops-2026",
        "source_version": entry["version"],
        "url": entry["url"],
        "source_sha256": entry["sha256"],
        "published_metric": "days from vacancy opening to first recorded hire",
        "by_seniority_days": dict(
            zip(("junior", "mid", "senior"), map(int, seniority.groups()), strict=True)
        ),
        "by_role_type_days": dict(
            zip(("technical", "business"), map(int, role_type.groups()), strict=True)
        ),
        "n": None,
        "median_interval_95": None,
        "generator_use": "external_comparison",
    }


def collect_measurements(minimum_calibration: int):
    release, artifacts = verified_inputs()
    by_id = {group["id"]: group for group in release["tables"]}

    def rows(table, fold):
        return list(iter_records(ROOT, by_id[table], artifacts, fold))

    experience = experience_histogram(rows("screening-200k", "train"))
    workbook = hrmd_review(rows("hrmd", "train"))
    probes = {
        table: binary_probe(table, lambda fold: rows(table, fold), minimum_calibration)
        for table in PROBES
    }
    return {
        "experience_months": experience,
        "hrmd_hire_to_join": workbook,
        "ashby_first_fill": ashby_review(),
        "binary_probes": probes,
    }
