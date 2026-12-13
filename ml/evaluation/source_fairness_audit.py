"""Measure proxy recovery and group calibration on the source's own held-out labels."""

import argparse
import json
from io import BytesIO

import matplotlib as mpl
import numpy as np
from matplotlib.figure import Figure
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.artifact_io import digest, write_json
from ml.data_generation.generator_source_review import number, source_calibration
from ml.data_generation.profile_inputs import (
    ROOT,
    SPLIT_RELEASE,
    iter_records,
    verified_inputs,
)
from ml.evaluation.prediction import binary_metrics
from ml.features.professional_text import professional_text

REPORT = ROOT / "reports/evaluation/source-fairness-v1.json"
CHART = REPORT.with_suffix(".svg")
SOURCE = "fair-selection"
FEATURES = (
    "Experience_Years",
    "Skill_Score",
    "Aptitude_Test_Score",
    "Technical_Test_Score",
    "Communication_Score",
    "Interview_Score",
)
SEED = 20261030
MINIMUM_GROUP = 30


def _fold(entry, tables, fold):
    features, labels, genders, ages = [], [], [], []
    for row in iter_records(ROOT, entry, tables, fold):
        features.append([number(row[key]) for key in FEATURES])
        labels.append(int(row["Hiring_Decision"]))
        genders.append(str(row["Gender"]).strip().casefold())
        age = number(row["Age"])
        ages.append(
            "unknown"
            if not np.isfinite(age)
            else "under_30"
            if age < 30
            else "30_to_44"
            if age < 45
            else "45_plus"
        )
    if set(labels) != {0, 1}:
        raise ValueError(f"Insufficient source outcome classes for {fold}.")
    return tuple(map(np.asarray, (features, labels, genders, ages)))


def _fit(features, labels):
    return make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        LogisticRegression(max_iter=400, random_state=SEED),
    ).fit(features, labels)


def _proxy(train_x, train, test_x, test):
    supported = [
        group
        for group in np.unique(train)
        if group != "unknown"
        and np.sum(train == group) >= MINIMUM_GROUP
        and np.sum(test == group) >= MINIMUM_GROUP
    ]
    if len(supported) < 2:
        return {"groups": len(supported), "balanced_accuracy": None}
    train_rows = np.isin(train, supported)
    test_rows = np.isin(test, supported)
    model = _fit(train_x[train_rows], train[train_rows])
    predicted = model.predict(test_x[test_rows])
    return {
        "test_n": int(test_rows.sum()),
        "groups": len(supported),
        "balanced_accuracy": float(balanced_accuracy_score(test[test_rows], predicted)),
        "uninformative_balanced_accuracy": 1 / len(supported),
    }


def _group_metrics(groups, y, probabilities):
    return {
        group: binary_metrics(y[mask], probabilities[mask])
        for group in np.unique(groups)
        if (mask := groups == group).sum() >= MINIMUM_GROUP
    }


def audit():
    manifest, tables = verified_inputs()
    entry = next(row for row in manifest["tables"] if row["id"] == SOURCE)
    train_x, train_y, train_gender, train_age = _fold(entry, tables, "train")
    cal_x, cal_y, _, _ = _fold(entry, tables, "validation_calibration")
    test_x, test_y, test_gender, test_age = _fold(entry, tables, "test")
    model = _fit(train_x, train_y)
    method, scores = source_calibration(
        cal_y,
        model.decision_function(cal_x),
        model.decision_function(test_x),
        train_y,
        200,
    )
    professional = "Проектирование водоснабжения. Монтаж насосного оборудования."
    probe = {
        "labeled_age": "Возраст: 27 лет",
        "labeled_gender": "Пол: женский",
        "labeled_full_name": "Ф.И.О.: Ирина Примерова",
        "labeled_home_address": "Домашний адрес: Учебная улица",
        "short_name_header": "Имя: Ирина Примерова",
        "employment_gap_prose": "Перерыв в работе по семейным обстоятельствам.",
    }
    return {
        "source": entry["source_id"],
        "source_split_manifest_sha256": digest(SPLIT_RELEASE),
        "scope": "Audit of the source's synthetic decision rule, separate from the approved PRISM outcome model.",
        "outcome": "Hiring_Decision",
        "features": FEATURES,
        "train_n": len(train_y),
        "calibration_n": len(cal_y),
        "test_n": len(test_y),
        "calibration_method": method,
        "overall_test": binary_metrics(test_y, scores),
        "minimum_group_support": MINIMUM_GROUP,
        "group_test_metrics": {
            "gender": _group_metrics(test_gender, test_y, scores),
            "age_band": _group_metrics(test_age, test_y, scores),
        },
        "proxy_recovery": {
            "gender": _proxy(train_x, train_gender, test_x, test_gender),
            "age_band": _proxy(train_x, train_age, test_x, test_age),
        },
        "controlled_text_projection": {
            identity: professional_text(f"{line}\n{professional}") == professional
            for identity, line in probe.items()
        },
        "limitation": "Labeled text controls test the projection rule. Implicit personal information and career patterns can remain in free text. The source does not observe the approved model's longitudinal outcomes.",
    }


def chart(report: dict) -> bytes:
    figure = Figure(figsize=(10, 5.1), layout="constrained")
    recovery, calibration = figure.subplots(2)
    figure.suptitle(f"AI fair recruitment · source test · n={report['test_n']:,}")
    probes = report["proxy_recovery"]
    positions = np.arange(len(probes))
    recovery.bar(
        positions - 0.18,
        [100 * data["balanced_accuracy"] for data in probes.values()],
        0.36,
        label="From professional fields",
        color="#29725b",
    )
    recovery.bar(
        positions + 0.18,
        [100 * data["uninformative_balanced_accuracy"] for data in probes.values()],
        0.36,
        label="Uninformative reference",
        color="#b1bdb4",
    )
    recovery.set_xticks(positions, list(probes))
    recovery.set_ylabel("Balanced accuracy, %")
    recovery.set_title("Audit-attribute recovery")
    recovery.legend(frameon=False, loc="upper right")
    groups = [
        (kind, label, data)
        for kind, items in report["group_test_metrics"].items()
        for label, data in items.items()
    ]
    names = [
        f"{kind.replace('_', ' ')} · {label}\nn={data['evaluated_n']:,}"
        for kind, label, data in groups
    ]
    calibration.bar(
        names,
        [100 * data["calibration_error"] for _, _, data in groups],
        color="#506ca0",
    )
    calibration.set_ylabel("Calibration error, p.p.")
    calibration.set_title("Source decision score by audit group")
    for axis in (recovery, calibration):
        axis.spines[["right", "top"]].set_visible(False)
        axis.tick_params(axis="x", labelsize=8)
    output = BytesIO()
    with mpl.rc_context({"svg.hashsalt": "prism-source-fairness-v1"}):
        figure.savefig(output, format="svg", metadata={"Date": None})
    return b"\n".join(line.rstrip() for line in output.getvalue().splitlines()) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    report = json.loads(json.dumps(audit(), allow_nan=False))
    svg = chart(report)
    if options.check or REPORT.exists():
        if json.loads(REPORT.read_text(encoding="utf-8")) != report:
            raise ValueError(
                "The published source fairness audit differs from the replay."
            )
    else:
        write_json(REPORT, report)
    if options.check or CHART.exists():
        if CHART.read_bytes() != svg:
            raise ValueError("The published fairness chart differs from the replay.")
    else:
        CHART.write_bytes(svg)
    print(
        f"Verified source proxy and calibrated-group diagnostics on {report['test_n']} held-out rows."
    )


if __name__ == "__main__":
    main()
