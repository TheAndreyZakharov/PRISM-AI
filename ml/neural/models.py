"""Local MLP and feature-tokenized transformer backbones for recruitment targets."""

from collections.abc import Mapping

import torch
from torch import Tensor, nn

from ml.data_generation.engineering_profiles import read_yaml
from ml.evaluation.definitions import CONFIG, quality_definitions

ARCHITECTURE = CONFIG / "neural_architecture_v1.yml"


class DenseBackbone(nn.Module):
    def __init__(
        self, numeric_fields, category_sizes, text_fields, text_dimension, config
    ):
        super().__init__()
        width = config["category_dimension"]
        self.categories = nn.ModuleList(
            nn.Embedding(size, width) for size in category_sizes
        )
        input_width = (
            2 * numeric_fields
            + width * len(category_sizes)
            + text_fields * text_dimension
        )
        layers = []
        for index, units in enumerate(config["hidden_widths"]):
            layers.extend((nn.Linear(input_width, units), nn.GELU()))
            if index < len(config["hidden_widths"]) - 1:
                layers.append(nn.Dropout(config["dropout"]))
            input_width = units
        self.output_width = input_width
        self.network = nn.Sequential(*layers)

    def forward(self, numeric, missing, categories, text):
        embedded = [
            layer(categories[:, index]) for index, layer in enumerate(self.categories)
        ]
        stacked = torch.cat(
            [numeric, missing.float(), *embedded, text.flatten(1)], dim=1
        )
        return self.network(stacked)


class FeatureTransformer(nn.Module):
    def __init__(
        self, numeric_fields, category_sizes, text_fields, text_dimension, config
    ):
        super().__init__()
        width = config["model_dimension"]
        self.output_width = width
        self.numeric_weight = nn.Parameter(torch.empty(numeric_fields, width))
        self.numeric_offset = nn.Parameter(torch.empty(numeric_fields, width))
        self.numeric_missing = nn.Parameter(torch.empty(numeric_fields, width))
        self.category_tokens = nn.ModuleList(
            nn.Embedding(size, width) for size in category_sizes
        )
        self.text_projection = nn.Linear(text_dimension, width)
        self.text_index = nn.Parameter(torch.empty(text_fields, width))
        self.class_token = nn.Parameter(torch.empty(1, 1, width))
        for parameter in (
            self.numeric_weight,
            self.numeric_offset,
            self.numeric_missing,
            self.text_index,
            self.class_token,
        ):
            nn.init.normal_(parameter, std=0.02)
        layer = nn.TransformerEncoderLayer(
            d_model=width,
            nhead=config["attention_heads"],
            dim_feedforward=config["feedforward_multiplier"] * width,
            dropout=config["dropout"],
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.transformer = nn.TransformerEncoder(
            layer,
            num_layers=config["blocks"],
            norm=nn.LayerNorm(width),
            enable_nested_tensor=False,
        )

    def forward(self, numeric, missing, categories, text):
        numbers = (
            numeric.unsqueeze(-1) * self.numeric_weight
            + self.numeric_offset
            + missing.unsqueeze(-1) * self.numeric_missing
        )
        category_tokens = [
            layer(categories[:, index]).unsqueeze(1)
            for index, layer in enumerate(self.category_tokens)
        ]
        text_tokens = self.text_projection(text) + self.text_index
        sequence = torch.cat(
            [
                self.class_token.expand(len(numeric), -1, -1),
                numbers,
                *category_tokens,
                text_tokens,
            ],
            dim=1,
        )
        return self.transformer(sequence)[:, 0]


class StageNetwork(nn.Module):
    def __init__(
        self, backbone: nn.Module, targets: tuple[str, ...], binary: tuple[str, ...]
    ):
        super().__init__()
        self.backbone = backbone
        self.binary_targets = frozenset(binary)
        self.heads = nn.ModuleDict(
            {name: nn.Linear(backbone.output_width, 1) for name in targets}
        )

    def forward(self, numeric, missing, categories, text) -> dict[str, Tensor]:
        shared = self.backbone(numeric, missing, categories, text)
        result = {}
        for name, layer in self.heads.items():
            value = layer(shared).squeeze(-1)
            result[name] = value if name in self.binary_targets else value.sigmoid()
        return result

    def predictions(self, logits: Mapping[str, Tensor]) -> dict[str, Tensor]:
        return {
            name: value.sigmoid() if name in self.binary_targets else value
            for name, value in logits.items()
        }


def build_network(
    method: str,
    numeric_fields: int,
    category_sizes: list[int],
    text_fields: int,
    text_dimension: int,
    targets: tuple[str, ...] | None = None,
) -> StageNetwork:
    config = read_yaml(ARCHITECTURE)
    dimensions = (numeric_fields, category_sizes, text_fields, text_dimension)
    if method == "mlp":
        backbone = DenseBackbone(*dimensions, config["mlp"])
    elif method in {"ft_transformer", "multitask_ft_transformer"}:
        backbone = FeatureTransformer(*dimensions, config["ft_transformer"])
    else:
        raise ValueError(f"Unknown neural model family {method}.")
    if targets is None:
        targets = (
            tuple(config["primary_target_heads"])
            if method == "multitask_ft_transformer"
            else (config["direct_quality_target"],)
        )
    return StageNetwork(backbone, targets, tuple(config["binary_targets"]))


def masked_multitask_loss(
    logits: Mapping[str, Tensor],
    targets: Mapping[str, Tensor],
    binary: frozenset[str],
    huber_delta: float,
) -> Tensor | None:
    losses = []
    for name, predicted in logits.items():
        actual = targets[name]
        valid = torch.isfinite(actual)
        if not valid.any():
            continue
        if name in binary:
            loss = nn.functional.binary_cross_entropy_with_logits(
                predicted[valid], actual[valid]
            )
        else:
            loss = nn.functional.huber_loss(
                predicted[valid], actual[valid], delta=huber_delta
            )
        losses.append(loss)
    return torch.stack(losses).mean() if losses else None


def combined_quality(
    prediction: Mapping[str, Tensor], weights: dict | None = None
) -> Tensor:
    coefficients = (
        quality_definitions()["quality_weights_v1"] if weights is None else weights
    )
    return (
        coefficients["performance"] * prediction["P"]
        + coefficients["retention_12m"] * prediction["R12"]
        + coefficients["adaptation"] * prediction["A"]
        + coefficients["ramp_up_speed"] * prediction["V"]
    )
