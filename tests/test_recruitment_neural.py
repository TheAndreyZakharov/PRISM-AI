import math

import pytest

torch = pytest.importorskip("torch")

from ml.neural.models import (  # noqa: E402
    build_network,
    combined_quality,
    masked_multitask_loss,
)


def test_multitask_loss_averages_available_heads_and_ignores_missing_rows():
    scores = {
        "P": torch.zeros(2, requires_grad=True),
        "R12": torch.zeros(2, requires_grad=True),
        "V": torch.zeros(2, requires_grad=True),
    }
    targets = {
        "P": torch.tensor([1.0, torch.nan]),
        "R12": torch.tensor([1.0, 0.0]),
        "V": torch.full((2,), torch.nan),
    }
    loss = masked_multitask_loss(scores, targets, frozenset({"R12"}), 1.0)
    assert loss is not None
    assert float(loss.detach()) == pytest.approx((0.5 + math.log(2)) / 2)
    loss.backward()
    assert scores["P"].grad.tolist() == pytest.approx([-0.5, 0.0])
    assert scores["V"].grad is None
    assert (
        masked_multitask_loss({"V": scores["V"]}, {"V": targets["V"]}, frozenset(), 1.0)
        is None
    )


def test_multitask_transformer_outputs_component_probabilities_and_weighted_quality():
    network = build_network("multitask_ft_transformer", 3, [4, 6], 2, 768).eval()
    with torch.inference_mode():
        logits = network(
            torch.zeros(2, 3),
            torch.ones(2, 3, dtype=torch.bool),
            torch.zeros(2, 2, dtype=torch.long),
            torch.zeros(2, 2, 768),
        )
    predictions = network.predictions(logits)
    assert set(predictions) == {"P", "R12", "A", "V"}
    for value in predictions.values():
        assert list(value.shape) == [2]
        assert ((value >= 0) & (value <= 1)).all()
    quality = combined_quality(predictions)
    assert ((quality >= 0) & (quality <= 1)).all()
    assert torch.equal(quality[:1], quality[1:])
