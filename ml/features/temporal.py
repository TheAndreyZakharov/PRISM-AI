"""Make a chronological development split without overlapping entities."""

from math import ceil


def temporal_partition(applications, proportion: float = 0.15) -> dict:
    """Keep the latest tied timestamps and purge their entities from earlier training."""
    if not 0 < proportion < 1:
        raise ValueError(
            "The temporal development fraction must be between zero and one."
        )
    ordered = sorted(applications, key=lambda app: app["available_at"])
    selection_count = ceil(len(ordered) * proportion)
    if not 0 < selection_count < len(ordered):
        raise ValueError(
            "The temporal comparison needs both earlier and later examples."
        )
    cutoff = ordered[-selection_count]["available_at"]
    latest = [app for app in ordered if app["available_at"] >= cutoff]
    people = {item["candidate_id"] for item in latest}
    openings = {item["vacancy_id"] for item in latest}
    earlier, excluded = [], []
    for item in ordered:
        if item["available_at"] >= cutoff:
            break
        partition = (
            excluded
            if item["candidate_id"] in people or item["vacancy_id"] in openings
            else earlier
        )
        partition.append(item["application_id"])
    return {
        "cutoff": cutoff,
        "train": earlier,
        "validation": [item["application_id"] for item in latest],
        "excluded_overlap": excluded,
    }
