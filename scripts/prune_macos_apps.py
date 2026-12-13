"""List or remove superseded generated macOS bundles, preserving release receipts."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def superseded(dist: Path) -> tuple[Path, list[Path]]:
    link = dist / "PRISM-AI.app"
    if not link.is_symlink():
        raise ValueError("Expected an active app symlink under dist.")
    active = link.resolve(strict=True)
    releases = dist / "releases"
    if (
        active.name != link.name
        or active.parent.parent != releases
        or not active.is_dir()
    ):
        raise ValueError("The active app must be a generated release.")
    receipt = json.loads((active.parent / "manifest.json").read_text(encoding="utf-8"))
    if receipt.get("variant") != "local_release" or not receipt.get("files"):
        raise ValueError("The active release receipt is missing its inventory.")
    apps = []
    for location in (releases, dist / "acceptance"):
        if not location.is_dir() or location.is_symlink():
            continue
        for directory in sorted(location.iterdir()):
            if not directory.is_dir() or directory.is_symlink():
                continue
            app = directory / link.name
            manifest = directory / "manifest.json"
            if app == active or not app.is_dir() or app.is_symlink():
                continue
            if not manifest.is_file() or manifest.is_symlink():
                continue
            previous = json.loads(manifest.read_text(encoding="utf-8"))
            if previous.get("variant") in {
                "local_release",
                "independent_acceptance",
            } and previous.get("files"):
                apps.append(app)
    return active, apps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Remove the listed bundles."
    )
    args = parser.parse_args()
    dist = ROOT / "dist"
    if dist.is_symlink():
        parser.error("Expected the local dist directory.")
    active, apps = superseded(dist)
    if args.apply:
        subprocess.run(
            ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(active)],
            check=True,
        )
    print(f"Keep {active.relative_to(ROOT)}", flush=True)
    for app in apps:
        if args.apply:
            if (dist / "PRISM-AI.app").resolve(strict=True) != active:
                raise ValueError("The active build changed during cleanup.")
            shutil.rmtree(app)
        print(
            f"{'Removed' if args.apply else 'Would remove'} {app.relative_to(ROOT)}",
            flush=True,
        )


if __name__ == "__main__":
    main()
