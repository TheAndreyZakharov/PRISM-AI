"""Check reference predictions after loading the exported bundle in isolation."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from ml.inference.bundle import load_manifest


@torch.inference_mode()
def run_export(model, inputs, batch_size: int):
    outputs = []
    for start in range(0, len(inputs[0]), batch_size):
        chunk = tuple(item[start : start + batch_size] for item in inputs)
        length = len(chunk[0])
        if length < batch_size:
            chunk = tuple(
                torch.cat(
                    (item, item[-1:].expand(batch_size - length, *item.shape[1:]))
                )
                for item in chunk
            )
        outputs.append(model(*chunk)[:length])
    return torch.cat(outputs)


@torch.inference_mode()
def replay(directory: Path):
    manifest = load_manifest(directory)
    torch.set_num_threads(2)
    results = {}
    for stage, spec in manifest["stages"].items():
        model = torch.export.load(directory / spec["export"]).module()
        with np.load(directory / spec["reference"], allow_pickle=False) as reference:
            args = [
                torch.from_numpy(reference[name])
                for name in ("numeric", "missing", "categories", "text")
            ]
            expected = reference["expected"]
        batch_size = manifest["export_batch_size"]
        values = run_export(model, args, batch_size).numpy()
        single = run_export(model, tuple(item[:1] for item in args), batch_size).numpy()
        maximum = float(
            max(
                np.max(np.abs(expected - values)), np.max(np.abs(expected[:1] - single))
            )
        )
        if (
            values.shape != expected.shape
            or not np.isfinite(values).all()
            or maximum > manifest["replay_absolute_tolerance"]
        ):
            raise ValueError(f"Exported prediction mismatch at {stage}.")
        results[stage] = {"rows": len(expected), "max_absolute_delta": maximum}
    return {
        "stages": results,
        "absolute_tolerance": manifest["replay_absolute_tolerance"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.directory), indent=2))


if __name__ == "__main__":
    main()
