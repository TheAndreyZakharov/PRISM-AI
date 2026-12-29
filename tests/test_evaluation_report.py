"""Check every published paired interval against its named metric."""

import json
from pathlib import Path


def test_paired_intervals_match_column_labels():
    directory = Path(__file__).resolve().parents[1] / "reports/synthetic/v2/models"
    metrics = json.loads((directory / "metrics.json").read_text())[
        "v2_stage_test_metrics"
    ]
    section = (
        (directory / "evaluation.md")
        .read_text()
        .split("### Linear-baseline paired bootstrap")[1]
        .split("###")[0]
    )
    header, _, *rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("|")
    ]
    assert set(header[1:]) == {"P MAE", "Q MAE", "V MAE", "R12 Brier", "A Brier"}
    assert {row[0] for row in rows} == set(metrics)
    for stage, *cells in rows:
        for name, cell in zip(header[1:], cells, strict=True):
            target, measure = name.split()
            paired = metrics[stage]["targets"][target]["paired_baseline_comparisons"]
            score = paired["linear"]["improvements"][measure.lower()]
            low, high = score["interval_95"]
            assert cell == f"{score['delta']:.4f} [{low:.4f}, {high:.4f}]"
