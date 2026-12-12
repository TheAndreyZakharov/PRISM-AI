"""Fit the five benchmark generators without access to evaluation rows."""

from itertools import combinations

import numpy as np
import pandas as pd
from scipy.special import xlogy

METHODS = ("conditional_dag", "bayesian_network", "gaussian_copula", "ctgan", "tvae")


def _encode(train: pd.DataFrame, config: dict) -> tuple[dict, dict]:
    values, states = {}, {}
    levels = config["empirical_tables"]["numeric_quantile_bins"]
    for name, column in train.items():
        if name in config["categorical_columns"]:
            categories, indices = np.unique(column.to_numpy(), return_inverse=True)
            states[name] = [np.asarray([category]) for category in categories]
        else:
            numeric = column.to_numpy()
            breaks = np.unique(np.quantile(numeric, np.linspace(0, 1, levels + 1)))[
                1:-1
            ]
            bins = np.searchsorted(breaks, numeric, side="right")
            observed, indices = np.unique(bins, return_inverse=True)
            states[name] = [numeric[bins == label] for label in observed]
        values[name] = indices
    return values, states


def _groups(columns: dict, parents: tuple[str, ...], state_sizes: dict, count: int):
    if not parents:
        return np.zeros(count, dtype=np.intp), 1
    dims = tuple(state_sizes[parent] for parent in parents)
    group_codes = np.ravel_multi_index(
        tuple(columns[parent] for parent in parents), dims
    )
    return group_codes, int(np.prod(dims))


def _count_table(
    encoded: dict, name: str, parents: tuple[str, ...], cardinalities: dict
) -> np.ndarray:
    states = cardinalities[name]
    groups, contexts = _groups(encoded, parents, cardinalities, len(encoded[name]))
    counts = np.bincount(groups * states + encoded[name], minlength=states * contexts)
    return counts.reshape(contexts, states)


def _learn_parents(codes: dict, sizes: dict, max_parents: int) -> dict:
    previous, result = [], {}
    for name in codes:
        best_score = -np.inf
        for count in range(min(max_parents, len(previous)) + 1):
            for options in combinations(previous, count):
                frequencies = _count_table(codes, name, options, sizes)
                totals = frequencies.sum(axis=1, keepdims=True)
                log_likelihood = (
                    xlogy(frequencies, frequencies).sum() - xlogy(totals, totals).sum()
                )
                parameters = len(frequencies) * (sizes[name] - 1)
                score = log_likelihood - 0.5 * parameters * np.log(len(codes[name]))
                if score > best_score:
                    result[name], best_score = options, score
        previous.append(name)
    return result


def _sample_states(counts, parents, name, sampled, sizes, options, rng, count):
    selected = np.full(count, -1, dtype=np.intp)
    for width in range(len(parents), -1, -1):
        groups, _ = _groups(sampled, parents[:width], sizes, count)
        distribution = counts[width]
        support = distribution.sum(axis=1)
        eligible = (selected < 0) & (
            (support[groups] >= options["minimum_conditional_support"]) | (width == 0)
        )
        for group in np.unique(groups[eligible]):
            rows = np.flatnonzero(eligible & (groups == group))
            smooth = distribution[group] + options["laplace_alpha"]
            selected[rows] = rng.choice(sizes[name], len(rows), p=smooth / smooth.sum())
    return selected


def _conditional_model(method: str, train: pd.DataFrame, config: dict, seed: int):
    codes, states = _encode(train, config)
    sizes = {name: len(values) for name, values in states.items()}
    parents = (
        {name: tuple(items) for name, items in config["fixed_dag_parents"].items()}
        if method == "conditional_dag"
        else _learn_parents(codes, sizes, config["bayesian_network"]["maximum_parents"])
    )
    rng = np.random.default_rng(seed)
    sampled, data = {}, {}
    size = config["sample_rows"]
    for name, conditioning in parents.items():
        counts = [
            _count_table(codes, name, conditioning[:width], sizes)
            for width in range(len(conditioning) + 1)
        ]
        draw = _sample_states(
            counts,
            conditioning,
            name,
            sampled,
            sizes,
            config["empirical_tables"],
            rng,
            size,
        )
        sampled[name] = draw
        values = np.empty(size, dtype=train[name].dtype)
        for index, observed in enumerate(states[name]):
            mask = draw == index
            values[mask] = rng.choice(observed, int(mask.sum()), replace=True)
        data[name] = values
    return pd.DataFrame(data), {
        "parents": {name: list(items) for name, items in parents.items()}
    }


def _sdv_model(method: str, train: pd.DataFrame, config: dict, seed: int):
    import torch
    from sdv.metadata import Metadata
    from sdv.single_table import (
        CTGANSynthesizer,
        GaussianCopulaSynthesizer,
        TVAESynthesizer,
    )

    options = config["sdv_models"]
    torch.set_num_threads(options["cpu_threads"])
    torch.manual_seed(seed)
    np.random.seed(seed)
    metadata = Metadata.load_from_dict(
        {
            "METADATA_SPEC_VERSION": "SINGLE_TABLE_V1",
            "columns": {
                name: {
                    "sdtype": "categorical"
                    if name in config["categorical_columns"]
                    else "numerical"
                }
                for name in train.columns
            },
        },
        single_table_name=config["source_table"],
    )
    dims = (options["hidden_dim"],) * 2
    defaults = {
        "epochs": options["epochs"],
        "batch_size": options["batch_size"],
        "embedding_dim": options["hidden_dim"],
        "enable_gpu": False,
    }
    match method:
        case "gaussian_copula":
            model = GaussianCopulaSynthesizer(metadata)
        case "ctgan":
            model = CTGANSynthesizer(
                metadata, generator_dim=dims, discriminator_dim=dims, **defaults
            )
        case "tvae":
            model = TVAESynthesizer(
                metadata, compress_dims=dims, decompress_dims=dims, **defaults
            )
        case _:
            raise ValueError(f"Unknown comparison method {method!r}.")
    model.fit(train)
    # SDV otherwise resets every sampler to the same fixed seed on its first call.
    model._set_random_state(seed)
    return model.sample(num_rows=config["sample_rows"]), {"class": type(model).__name__}


def generate(method: str, train: pd.DataFrame, config: dict, seed: int):
    if method in METHODS[:2]:
        return _conditional_model(method, train, config, seed)
    return _sdv_model(method, train, config, seed)
