import numpy as np
import torch

from ml.inference.replay import run_export
from ml.inference.stage_model import Features, explain, new_network, unavailable_reason


def test_partial_matching_preserves_prediction_eligibility():
    inputs = {
        "categorical": {"vacancy_family": 2},
        "missing": {
            "match_score": True,
            "relevant_experience_months": True,
            "skill_score": True,
            "qualification_score": True,
        },
        "text": {"resume_text": "Монтаж трубопроводов", "vacancy_text": "Монтажник"},
    }
    assert unavailable_reason(inputs) is None
    inputs["text"]["resume_text"] = None
    assert unavailable_reason(inputs) == "missing_professional_evidence"
    inputs["missing"]["skill_score"] = False
    assert unavailable_reason(inputs) is None
    inputs["categorical"]["vacancy_family"] = 1
    assert unavailable_reason(inputs) == "unsupported_role_family"


def test_fixed_batch_export_replays_single_input_and_final_partial_batch():
    class FixedBatch(torch.nn.Module):
        def forward(self, value):
            assert len(value) == 4
            return value * 2

    tensor = torch.arange(5, dtype=torch.float32).unsqueeze(1)
    output = run_export(FixedBatch(), (tensor,), 4)
    torch.testing.assert_close(output, tensor * 2)


def test_grouped_shapley_reconstructs_calibrated_quality():
    state = {
        "numeric": {"score": {"imputed": 0.5, "center": 0.5, "scale": 1.0}},
        "categorical": {"vacancy_family": {"role": 2}},
    }
    network = new_network(state, embedding_dimension=4)
    inputs = Features(
        torch.tensor([[0.4]]),
        torch.tensor([[False]]),
        torch.tensor([[2]]),
        torch.from_numpy(np.full((1, 2, 4), 0.5, dtype=np.float32)),
    )
    calibration = {name: {"slope": 1.0, "intercept": 0.0} for name in ("A", "R12")}
    weights = {
        "performance": 0.4,
        "retention_12m": 0.25,
        "adaptation": 0.2,
        "ramp_up_speed": 0.15,
    }
    result = explain(
        network, inputs, state, calibration, weights, seed=10, permutations=4
    )
    error = (
        sum(result["contributions"].values())
        + result["reference_q"]
        - result["prediction_q"]
    )
    assert abs(error) < 1e-6


def test_release_registry_refuses_export_that_failed_final_gates(tmp_path, monkeypatch):
    from ml.artifact_io import digest, write_json
    from ml.features.stages import stage_contract
    from ml.modeling import register_release

    root = tmp_path / "evaluation"
    candidate = root / "candidate"
    bundle = candidate / "bundle"
    bundle.mkdir(parents=True)
    (bundle / "preprocessors.json").write_text("{}", encoding="utf-8")
    manifest = {
        "version": "candidate",
        "status": "exported",
        "feature_schema": stage_contract()["version"],
        "stages": {},
        "files": {"preprocessors.json": digest(bundle / "preprocessors.json")},
    }
    write_json(bundle / "manifest.json", manifest)
    write_json(
        candidate / "final-evaluation.json",
        {
            "bundle_manifest_sha256": digest(bundle / "manifest.json"),
            "fold": "test",
            "passed": False,
            "failures": ["offer/Q/relative_to_baseline"],
        },
    )
    monkeypatch.setattr(register_release, "D5", root)
    monkeypatch.setattr(register_release, "REGISTRY", tmp_path / "registry")
    import pytest

    with pytest.raises(ValueError, match="passed its linked final evaluation"):
        register_release.register("candidate")
    assert not (tmp_path / "registry").exists()


def test_rollback_requires_an_intact_approved_release(tmp_path, monkeypatch):
    import pytest

    from ml.artifact_io import digest, write_json
    from ml.features.stages import stage_contract
    from ml.modeling import register_release

    registry = tmp_path / "registry"
    monkeypatch.setattr(register_release, "REGISTRY", registry)

    def prepared(name, *, passed=True):
        directory = registry / name
        directory.mkdir(parents=True)
        schema = stage_contract()
        stages = dict.fromkeys(
            schema["checkpoints"],
            {
                "export": "export.pt2",
                "weights": "weights.pt",
                "reference": "reference.json",
            },
        )
        for filename in (
            "export.pt2",
            "weights.pt",
            "reference.json",
            "preprocessors.json",
            "replay.json",
            "MODEL_CARD.md",
        ):
            (directory / filename).write_text(name, encoding="utf-8")
        linked = digest(directory / "export.pt2")
        write_json(
            directory / "final-evaluation.json",
            {
                "bundle_manifest_sha256": linked,
                "fold": "test",
                "passed": passed,
                "failures": [],
                "stages": stages,
            },
        )
        write_json(
            directory / "manifest.json",
            {
                "version": name,
                "status": "approved",
                "feature_schema": schema["version"],
                "stages": stages,
                "evaluated_bundle_sha256": linked,
                "files": {path.name: digest(path) for path in directory.iterdir()},
            },
        )
        return directory

    first = prepared("v1")
    second = prepared("v2")
    prepared("rejected", passed=False)
    register_release.activate("v1")
    register_release.activate("v2")
    assert (registry / "approved").resolve() == second.resolve()
    register_release.activate("v1")
    assert (registry / "approved").resolve() == first.resolve()
    with pytest.raises(ValueError, match="linked final evaluation"):
        register_release.activate("rejected")
    (second / "weights.pt").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid model bundle file"):
        register_release.activate("v2")
    assert (registry / "approved").resolve() == first.resolve()
