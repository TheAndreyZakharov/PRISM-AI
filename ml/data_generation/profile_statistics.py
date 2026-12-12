"""Export train-only aggregates and keep source values inside the profile process."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from itertools import combinations, product
from math import sqrt
from typing import Any

import numpy as np
import pandas as pd
from scipy import ndimage, stats
from sklearn.metrics import mutual_info_score

OTHER = "(other)"
MISSING = {"", "nan", "null", "none", "n/a", "<na>"}
QUANTILES = [0.01, 0.05, 0.25, 0.50, 0.75, 0.95, 0.99, 1.00]
Z95 = 1.959963984540054


@dataclass
class ProfileFrame:
    raw: pd.DataFrame
    numeric: pd.DataFrame
    categorical: pd.DataFrame
    dates: pd.DataFrame

    def features(self) -> pd.DataFrame:
        return pd.concat([self.numeric, self.categorical], axis=1)


def clean_text(values: pd.Series) -> pd.Series:
    cleaned = (
        values.astype("string")
        .str.normalize("NFKC")
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )
    return cleaned.mask(cleaned.str.casefold().isin(MISSING))


def word_count(value: Any) -> float:
    if isinstance(value, list):
        return float(len(value))
    if not isinstance(value, str) or value.strip().casefold() in MISSING:
        return np.nan
    return float(len(value.split()))


def prepare(frame: pd.DataFrame, policy: dict[str, Any]) -> ProfileFrame:
    targets = [
        *policy.get("numeric", []),
        *policy.get("categories", []),
        *policy.get("dates", {}),
        *policy.get("lengths", []),
        *policy.get("canonical", {}),
        *[name for names in policy["roles"].values() for name in names],
    ]
    unknown = sorted(set(targets) - set(frame.columns))
    if unknown:
        raise ValueError(f"Unknown source-policy columns: {unknown}")
    numeric = pd.DataFrame(
        {
            column: pd.to_numeric(frame[column], errors="coerce").replace(
                [np.inf, -np.inf], np.nan
            )
            for column in policy.get("numeric", [])
        },
        index=frame.index,
    )
    for column in policy.get("lengths", []):
        numeric[f"{column}__words"] = frame[column].map(word_count)
    categorical = pd.DataFrame(
        {column: clean_text(frame[column]) for column in policy.get("categories", [])},
        index=frame.index,
    )
    dates = pd.DataFrame(
        {
            column: pd.to_datetime(
                frame[column]
                if pattern != "xlsx-date"
                else frame[column].map(
                    lambda value: (
                        value.isoformat()[:10]
                        if isinstance(value, (date, datetime))
                        else value
                    )
                ),
                format=pattern if pattern != "xlsx-date" else "%Y-%m-%d",
                errors="coerce",
            )
            for column, pattern in policy.get("dates", {}).items()
        },
        index=frame.index,
    )
    for name, (start, end) in policy.get("durations", {}).items():
        days = (dates[end] - dates[start]).dt.days
        numeric[name] = days.mask(days < 0)
    return ProfileFrame(frame, numeric, categorical, dates)


def scalar(number: Any) -> float | None:
    value = float(number)
    return value if np.isfinite(value) else None


def wilson(successes: int, total: int) -> tuple[float, float]:
    if total < 1 or not 0 <= successes <= total:
        raise ValueError("A binomial interval requires successes within the sample.")
    proportion = successes / total
    factor = 1 + Z95**2 / total
    center = (proportion + Z95**2 / (2 * total)) / factor
    width = (
        Z95
        * sqrt((proportion * (1 - proportion) + Z95**2 / (4 * total)) / total)
        / factor
    )
    return min(proportion, max(0.0, center - width)), max(
        proportion, min(1.0, center + width)
    )


def discrete_counts(
    series: pd.Series, minimum: int
) -> tuple[pd.Series, dict[str, int]]:
    observed = series.dropna()
    counts = observed.value_counts()
    allowed = [
        label
        for label, count in counts.items()
        if count >= minimum
        and not any(term in label for term in ("@", "://", "\n"))
        and len(label) <= 120
    ][:18]
    pooled = series.mask(series.notna() & ~series.isin(allowed), OTHER)
    return pooled, {str(k): int(v) for k, v in pooled.value_counts().items()}


def describe_fields(
    frame: ProfileFrame, policy: dict[str, Any]
) -> list[dict[str, Any]]:
    roles = {
        field: role for role, columns in policy["roles"].items() for field in columns
    }
    rows = []
    for column, series in frame.raw.items():
        # Keep unreviewed string values within this process. Cardinality and missingness are safe outputs.
        cleaned = series.map(
            lambda item: (
                " ".join(str(x) for x in item) if isinstance(item, list) else item
            )
        )
        cleaned = clean_text(cleaned)
        count = int(cleaned.notna().sum())
        unique = int(cleaned.nunique())
        kind = (
            "number"
            if column in frame.numeric
            else "category"
            if column in frame.categorical
            else "date"
            if column in frame.dates
            else "text_or_identifier"
        )
        row = {
            "field": column,
            "role": roles.get(column, "unknown"),
            "canonical": policy.get("canonical", {}).get(column),
            "kind": kind,
            "unit": policy.get("units", {}).get(column, "source_value"),
            "missing": int(len(series) - count),
            "distinct": unique,
            "constant": unique <= 1,
            "duplicate_nonempty": count - unique,
        }
        if kind == "category":
            lowered = cleaned.str.casefold()
            row["spelling_variant_count"] = unique - int(lowered.nunique())
        if kind in {"number", "date"}:
            parsed = frame.numeric[column] if kind == "number" else frame.dates[column]
            row["invalid_nonempty"] = int((cleaned.notna() & parsed.isna()).sum())
        rows.append(row)
    return rows


def number_profile(series: pd.Series) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    values = series.dropna().to_numpy(dtype=float)
    count = len(values)
    if not count:
        return {"count": 0}, []
    q = dict(zip(QUANTILES, np.quantile(values, QUANTILES), strict=True))
    iqr = q[0.75] - q[0.25]
    valid = (values >= q[0.25] - 1.5 * iqr) & (values <= q[0.75] + 1.5 * iqr)
    median_interval = None
    if count >= 6:
        rank = max(1, int(stats.binom.ppf(0.025, count, 0.5)))
        low, high = rank - 1, count - rank
        ordered_bounds = np.partition(values, (low, high))
        median_interval = [scalar(ordered_bounds[low]), scalar(ordered_bounds[high])]
    summary = {
        "count": count,
        "mean": scalar(values.mean()),
        "std": scalar(values.std(ddof=1)) if count > 1 else None,
        "min": scalar(values.min()),
        "percentiles": {
            str(round(key * 100)): scalar(value) for key, value in q.items()
        },
        "iqr_outliers": int((~valid).sum()),
        "whisker_low": scalar(values[valid].min()),
        "whisker_high": scalar(values[valid].max()),
        "median_interval_95": median_interval,
    }
    freq, edges = np.histogram(values, bins=20)
    # A binned kernel density avoids publishing individual observations.
    widths = np.diff(edges)
    nondegenerate = count > 1 and values.max() > values.min()
    sigma = (
        max(0.7, float(values.std()) * count**-0.2 / widths[0])
        if nondegenerate
        else 0.7
    )
    density = ndimage.gaussian_filter1d(
        freq.astype(float), sigma=min(8.0, sigma), mode="reflect"
    ) / (count * widths)
    bins = [
        {"left": scalar(lo), "right": scalar(hi), "count": int(n), "density": scalar(k)}
        for lo, hi, n, k in zip(edges[:-1], edges[1:], freq, density, strict=True)
    ]
    return summary, bins


def numeric_bucket(series: pd.Series, maximum: int = 10) -> pd.Series:
    valid = series.dropna()
    bins = pd.Series(pd.NA, index=series.index, dtype="string")
    if valid.empty:
        return bins
    if valid.nunique() == 1:
        bins.loc[valid.index] = "constant"
        return bins
    cuts = pd.qcut(valid, q=min(maximum, valid.nunique()), duplicates="drop")
    bins.loc[valid.index] = cuts.astype("string")
    return bins


def contingency(left: pd.Series, right: pd.Series) -> tuple[np.ndarray, int]:
    good = left.notna() & right.notna()
    x, xv = pd.factorize(left[good], sort=True)
    y, yv = pd.factorize(right[good], sort=True)
    obs = np.bincount(x * len(yv) + y, minlength=len(xv) * len(yv)).reshape(
        len(xv), len(yv)
    )
    return obs, len(x)


def associations(
    frame: ProfileFrame, pooled: dict[str, pd.Series], minimum: int
) -> list[dict[str, Any]]:
    results = []
    columns = list(frame.numeric)
    valid = frame.numeric.notna().astype("int64")
    counts = valid.T @ valid
    for method in ("pearson", "spearman"):
        corr = frame.numeric.corr(method=method, min_periods=minimum)
        for left, right in combinations(columns, 2):
            results.append(
                {
                    "left": left,
                    "right": right,
                    "metric": method,
                    "n": int(counts.loc[left, right]),
                    "value": scalar(corr.loc[left, right]),
                }
            )
    for left, right in combinations(pooled, 2):
        obs, n = contingency(pooled[left], pooled[right])
        denominator = min(obs.shape, default=0) - 1
        score = (
            stats.chi2_contingency(obs, correction=False).statistic
            if n >= minimum and denominator > 0
            else None
        )
        results.append(
            {
                "left": left,
                "right": right,
                "metric": "cramers_v",
                "n": n,
                "value": float(sqrt(score / (n * denominator)))
                if score is not None
                else None,
            }
        )
    if pooled:
        binned = {column: numeric_bucket(frame.numeric[column]) for column in columns}
        for left, right in product(columns, pooled):
            obs, n = contingency(binned[left], pooled[right])
            score = (
                mutual_info_score(None, None, contingency=obs)
                if n >= minimum and min(obs.shape) > 1
                else None
            )
            results.append(
                {
                    "left": left,
                    "right": right,
                    "metric": "binned_mutual_information_nats",
                    "n": n,
                    "value": scalar(score) if score is not None else None,
                }
            )
    return results


def conditional_profile(
    frame: ProfileFrame, pooled: dict[str, pd.Series], target: str | None, minimum: int
) -> list[dict[str, Any]]:
    results = []
    if target in pooled:
        label = pooled[target]
        for column in frame.numeric:
            sample = pd.DataFrame(
                {"group": label, "value": frame.numeric[column]}
            ).dropna()
            for outcome, group in sample.groupby("group", sort=True):
                if len(group) >= minimum:
                    summary, bins = number_profile(group["value"])
                    results.append(
                        {
                            "field": column,
                            "target": target,
                            "group": str(outcome),
                            "type": "numeric_by_label",
                            "summary": summary,
                            "bins": bins,
                        }
                    )
        for column, series in pooled.items():
            if column == target:
                continue
            pairs = pd.DataFrame({"group": series, "label": label}).dropna()
            for segment, group in pairs.groupby("group", sort=True):
                if len(group) < minimum:
                    continue
                raw_counts = group["label"].value_counts()
                count_by_value = Counter()
                for name, amount in raw_counts.items():
                    count_by_value[name if amount >= minimum else OTHER] += int(amount)
                for outcome, amount in sorted(count_by_value.items()):
                    if amount >= minimum:
                        lo, hi = wilson(amount, len(group))
                        results.append(
                            {
                                "field": column,
                                "target": target,
                                "group": str(segment),
                                "label": str(outcome),
                                "type": "label_rate",
                                "count": amount,
                                "n": len(group),
                                "rate": amount / len(group),
                                "interval": [lo, hi],
                            }
                        )
    elif target in frame.numeric:
        predictors = dict(pooled)
        predictors.update(
            {
                column: numeric_bucket(frame.numeric[column])
                for column in frame.numeric
                if column != target
            }
        )
        for column, series in predictors.items():
            sample = pd.DataFrame(
                {"group": series, "value": frame.numeric[target]}
            ).dropna()
            for segment, group in sample.groupby("group", sort=True):
                if len(group) >= minimum:
                    summary, bins = number_profile(group["value"])
                    results.append(
                        {
                            "field": column,
                            "target": target,
                            "group": str(segment),
                            "type": "target_by_group",
                            "summary": summary,
                            "bins": bins,
                        }
                    )
    return results


def aggregate_profile(
    frame: ProfileFrame, policy: dict[str, Any], minimum: int
) -> dict[str, Any]:
    pooled = {}
    categories = {}
    for column, series in frame.categorical.items():
        pooled[column], counts = discrete_counts(series, minimum)
        total = int(series.notna().sum())
        entries = []
        for label, count in counts.items():
            if count >= minimum:
                interval = wilson(count, total)
                entries.append(
                    {
                        "level": label,
                        "count": count,
                        "n": total,
                        "share": count / total,
                        "interval": list(interval),
                    }
                )
        categories[column] = entries

    numbers, histograms = {}, {}
    for column, series in frame.numeric.items():
        numbers[column], histograms[column] = number_profile(series)
    temporal = {}
    for column, series in frame.dates.items():
        counts = series.dt.to_period("M").value_counts().sort_index()
        temporal[column] = {
            str(key): int(count) for key, count in counts.items() if count >= minimum
        }
    fields = describe_fields(frame, policy)
    duplicate_keys = frame.raw.map(
        lambda value: tuple(value) if isinstance(value, list) else value
    )
    target = policy.get("diagnostic", {}).get("target")
    durations = {
        name: {
            "start": start,
            "end": end,
            "negative_intervals_omitted": int(
                (frame.dates[end] < frame.dates[start]).sum()
            ),
            "missing_endpoint": int(
                (frame.dates[start].isna() | frame.dates[end].isna()).sum()
            ),
            "unit": "calendar_days",
        }
        for name, (start, end) in policy.get("durations", {}).items()
    }
    return {
        "rows": len(frame.raw),
        "duplicate_rows": int(duplicate_keys.duplicated().sum()),
        "fields": fields,
        "numeric": numbers,
        "histograms": histograms,
        "categories": categories,
        "temporal": temporal,
        "durations": durations,
        "associations": associations(frame, pooled, minimum),
        "conditional": conditional_profile(frame, pooled, target, minimum),
    }
