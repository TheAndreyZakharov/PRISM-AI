from pathlib import Path

import pytest

from ml.data_generation.profile_inputs import iter_records
from ml.data_generation.source_inventory import sha256_file
from ml.data_generation.source_splits import TableInput


def test_profile_input_filters_before_returning_source_values(tmp_path: Path) -> None:
    relative = "downloads/source/v1/source.csv"
    raw = tmp_path / relative
    raw.parent.mkdir(parents=True)
    raw.write_text("field\ntraining\nselection\ncalibration\nheld-out\n")
    membership = tmp_path / "memberships.csv"
    membership.write_text(
        "file,row_number,group_id,split,temporal_split\n"
        f"{relative},1,1,train,train\n"
        f"{relative},2,2,validation_select,validation\n"
        f"{relative},3,3,validation_calibration,train\n"
        f"{relative},4,4,test,outside_development\n"
    )
    data = TableInput(
        "source",
        {
            "file": relative,
            "sha256": f"sha256:{sha256_file(raw)}",
            "version": "v1",
            "media": "csv",
        },
        {"rows": 4, "encoding": "utf-8", "delimiter": ","},
    )
    entry = {
        "id": "source",
        "source_id": "source",
        "inputs": [data.evidence()],
        "membership_path": "memberships.csv",
        "membership_sha256": f"sha256:{sha256_file(membership)}",
        "counts": {
            "train": 1,
            "validation_select": 1,
            "validation_calibration": 1,
            "test": 1,
        },
        "temporal": {"status": "ready"},
    }
    assert list(iter_records(tmp_path, entry, [data])) == [{"field": "training"}]
    assert list(
        iter_records(tmp_path, entry, [data], fold="validation_calibration")
    ) == [{"field": "calibration"}]
    assert list(
        iter_records(tmp_path, entry, [data], fold="validation", temporal=True)
    ) == [{"field": "selection"}]
    assert list(iter_records(tmp_path, entry, [data], fold="test")) == [
        {"field": "held-out"}
    ]
    membership.write_text(membership.read_text().replace("held-out", "tamper") + "\n")
    with pytest.raises(ValueError, match="Membership checksum changed"):
        list(iter_records(tmp_path, entry, [data]))
