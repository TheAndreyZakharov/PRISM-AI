"""Structured progress messages for the local training launcher."""

import json
import math
import os

PREFIX = "PRISM_TRAINING_EVENT "


def emit(phase: str, done: int, total: int, **details) -> None:
    if os.environ.get("PRISM_TRAINING_EVENTS") == "1":
        payload = {
            key: None
            if isinstance(value, float) and not math.isfinite(value)
            else value
            for key, value in details.items()
        }
        print(
            PREFIX
            + json.dumps({"phase": phase, "done": done, "total": total, **payload}),
            flush=True,
        )
