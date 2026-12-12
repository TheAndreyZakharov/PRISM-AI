import pytest

pd = pytest.importorskip("pandas")

from ml.data_generation.profile_statistics import (  # noqa: E402
    aggregate_profile,
    number_profile,
    prepare,
    wilson,
)
from ml.data_generation.source_diagnostics import token_shape_frame  # noqa: E402


def test_profile_uses_safe_categories_and_records_observed_duration_only():
    data = pd.DataFrame(
        {
            "id": ["synthetic-private-id"] * 32,
            "kind": ["known"] * 30 + ["person@example.org"] * 2,
            "target": ["yes"] * 20 + ["no"] * 12,
            "value": list(range(31)) + [1000],
            "start": ["2025-05-01"] * 32,
            "end": ["2025-05-04"] * 30 + ["2025-04-01", ""],
        }
    )
    policy = {
        "roles": {
            "id": ["id"],
            "selection": ["kind", "value"],
            "target": ["target"],
            "post_hire": ["start", "end"],
        },
        "numeric": ["value"],
        "categories": ["kind", "target"],
        "dates": {"start": "%Y-%m-%d", "end": "%Y-%m-%d"},
        "durations": {"observed_days": ["start", "end"]},
        "diagnostic": {"target": "target"},
    }
    payload = aggregate_profile(prepare(data, policy), policy, minimum=10)
    assert payload["numeric"]["value"]["iqr_outliers"] == 1
    assert payload["numeric"]["observed_days"]["count"] == 30
    assert payload["durations"]["observed_days"]["negative_intervals_omitted"] == 1
    assert payload["durations"]["observed_days"]["missing_endpoint"] == 1
    assert payload["categories"]["kind"][0]["count"] == 30
    assert "person@example.org" not in repr(payload)
    assert "synthetic-private-id" not in repr(payload)
    assert any(row["type"] == "label_rate" for row in payload["conditional"])


def test_numeric_profile_preserves_total_and_wilson_covers_probability():
    stats, bins = number_profile(pd.Series([0, 0, 10, 10, float("nan")]))
    assert stats["count"] == sum(item["count"] for item in bins) == 4
    assert stats["percentiles"]["50"] == 5
    lo, hi = wilson(20, 50)
    assert 0 < lo < 0.4 < hi < 1
    assert wilson(0, 10)[0] == 0
    assert wilson(10, 10)[1] == 1


def test_skillspan_shape_diagnostic_excludes_raw_tokens():
    frame = prepare(
        pd.DataFrame(
            {"tokens": [["Refit", "duct-work", "12"]], "tags_skill": [["B", "I", "O"]]}
        ),
        {"roles": {"vacancy": ["tokens"], "target": ["tags_skill"]}},
    )
    diagnostic = {
        "target": "target",
        "token_columns": ["tokens", "tags_skill"],
        "features": ["token_length", "contains_hyphen"],
    }
    transformed = token_shape_frame(frame, diagnostic)
    assert transformed.categorical["target"].tolist() == ["skill", "skill", "outside"]
    assert set(transformed.numeric) == {"token_length", "contains_hyphen"}
    assert "duct-work" not in transformed.raw.to_string()
