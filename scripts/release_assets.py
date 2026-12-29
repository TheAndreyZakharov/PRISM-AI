"""Prepare local release assets without creating or publishing a GitHub release."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.bundle_manifest import inventory
from services.api.readiness import DATABASE_REVISION

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1_500_000_000
D3 = Path(".local/d3")
EXCLUDED = {".DS_Store", ".lock", "checkpoint.pt", "progress.json"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path, expected):
    if path.is_symlink() or not path.is_file() or "sha256:" + digest(path) != expected:
        raise ValueError(f"Missing or altered resource: {path}")


def collect(folder, suffixes):
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError(folder)
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix in suffixes and path.name not in EXCLUDED:
            yield path


def check_source(path):
    if path.resolve() != ROOT / path or path.is_absolute() or ".." in path.parts:
        raise ValueError(path)
    if any(p.startswith(".env") or p == ".git" for p in path.parts):
        raise ValueError(path)
    if path.suffix in {".json", ".jsonl", ".yml", ".md", ".txt"}:
        data = path.read_bytes()
        if any(
            key in data for key in (b"/Users/", b"cfut_", b"@gmail.com", b"Bearer ")
        ):
            raise ValueError(f"Review sensitive content in {path}")
    with path.open("rb") as stream:
        if stream.read(48).startswith(b"version https://git-lfs.github.com/spec/"):
            raise ValueError(f"Unresolved LFS pointer: {path}")


def groups():
    for version, run in (("v1", "fresh-v1"), ("v2", "synthetic-v2-full")):
        dataset = Path("data/synthetic") / version
        manifest = dataset / "manifest.json"
        items = [manifest]
        for split in json.loads(manifest.read_text())["files"].values():
            for record in split.values():
                path = dataset / record["path"]
                checked(path, record["sha256"])
                items.append(path)
        yield "synthetic-" + version, items
        root = D3 / "training-runs" / run
        items = [root / "inputs.json", root / "summary.json"]
        for name in (
            "baselines",
            "observed-baselines",
            "classical",
            "neural",
            "vacancy",
            "survival",
            "matching-documents",
        ):
            items.extend(
                collect(root / name, {".pt", ".joblib", ".json", ".npy", ".npz"})
            )
        if (
            sum(p.name == "weights.pt" for p in items) != 100
            or sum(p.suffix == ".joblib" for p in items) != 501
        ):
            raise ValueError(f"Incomplete training run: {run}")
        for path in items:
            if path.name == "weights.pt":
                checked(
                    path,
                    json.loads(path.with_name("manifest.json").read_text())[
                        "weights_sha256"
                    ],
                )
            if path.suffix == ".joblib" and path.name.startswith("seed-"):
                seeds = json.loads(path.with_name("manifest.json").read_text())[
                    "refits"
                ]
                checked(
                    path,
                    next(
                        row["artifact_sha256"]
                        for row in seeds
                        if row["seed"] == int(path.stem[5:])
                    ),
                )
        yield "weights-" + version, items
        yield (
            "features-" + version,
            [
                p
                for prefix in ("stage-data-", "e5-cache-")
                for p in collect(D3 / (prefix + version), {".npz", ".json"})
            ],
        )
    yield "evaluation-v2", evaluation_inputs()
    encoder = D3 / "e5/acquisition.json"
    receipt = json.loads(encoder.read_text())
    files = [encoder]
    for name, row in receipt["files"].items():
        path = Path(receipt["local_directory"]) / name
        checked(path, row["sha256"])
        files.append(path)
    yield "multilingual-e5-base", files
    yield (
        "model-registry",
        [
            path
            for name in (
                "candidate-v2",
                "synthetic-v2-20261215",
                "vacancy-cost-time-v1",
            )
            for path in collect(
                Path("ml/artifacts") / name, {".md", ".pt", ".pt2", ".json", ".npz"}
            )
        ],
    )
    yield (
        "corpus-and-sources",
        [
            path
            for name in ("corpus", "config", "sources", "processed")
            for path in collect(
                Path("data") / name,
                {".json", ".jsonl", ".yml", ".txt", ".pdf", ".docx", ".csv"},
            )
        ],
    )


def evaluation_inputs():
    base = Path(".local/d5/synthetic-v2-candidate")
    report = base / "final-evaluation.json"
    approved = Path("ml/artifacts/synthetic-v2-20261215/final-evaluation.json")
    if digest(approved) != digest(report):
        raise ValueError("Evaluation differs from the active registry")
    proof = json.loads(report.read_text())["test_predictions"]
    prediction = base / "test-predictions.npz"
    if proof["contains_direct_identifiers"] is not False:
        raise ValueError("Review evaluation data before distribution")
    checked(prediction, proof["sha256"])
    return [
        *collect(Path(".local/d4/synthetic-v2-candidate"), {".pt", ".json"}),
        report,
        prediction,
        base / "thresholds.json",
        base / "test-threshold-metrics.json",
        base / "test-opening.json",
    ]


def archive(target, files):
    hashes = []
    with ZipFile(target, "x", ZIP_DEFLATED, compresslevel=4) as bundle:
        for path in files:
            check_source(path)
            hashes.append(f"{digest(path)}  {path.as_posix()}\n")
            bundle.write(path)
        bundle.writestr(target.stem + ".sha256", "".join(hashes))


def verify_zip(path):
    with ZipFile(path) as bundle:
        broken = bundle.testzip()
        if broken or not bundle.namelist():
            raise ValueError(f"Invalid archive {path}: {broken}")


def parts(path, limit=LIMIT):
    if path.stat().st_size <= limit:
        return [path]
    result = []
    with path.open("rb") as source:
        while source.tell() < path.stat().st_size:
            part = path.with_name(f"{path.name}.{len(result) + 1:03}")
            with part.open("xb") as output:
                remaining = limit
                while remaining and (block := source.read(min(remaining, 2**20))):
                    output.write(block)
                    remaining -= len(block)
            result.append(part)
    path.unlink()
    return result


def package(build, destination):
    app = build / "PRISM-AI.app"
    manifest = json.loads((build / "manifest.json").read_text())
    if (
        manifest["database_revision"] != DATABASE_REVISION
        or manifest["variant"] != "local_release"
    ):
        raise ValueError("Use a current release build")
    if manifest["prediction_model"]["version"] != "synthetic-v2-20261215":
        raise ValueError("Unexpected prediction model")
    if inventory(app.resolve()) != manifest["files"]:
        raise ValueError("Application differs from its build manifest")
    for name in manifest["files"]:
        if any(
            part.startswith(".env") or part in {"profiles", ".git"}
            for part in Path(name).parts
        ) or name.endswith((".sqlite3", ".db-wal")):
            raise ValueError(f"Review bundle resource: {name}")
    subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
    (destination / "build-manifest.json").write_bytes(
        (build / "manifest.json").read_bytes()
    )
    target = destination / "PRISM-AI-macOS-arm64.zip"
    subprocess.run(
        [
            "ditto",
            "-c",
            "-k",
            "--zlibCompressionLevel",
            "3",
            "--norsrc",
            "--keepParent",
            app,
            target,
        ],
        check=True,
    )
    entries = []
    for name, files in [("macOS-arm64", None), *groups()]:
        if files is not None:
            target = destination / f"PRISM-AI-{name}.zip"
            archive(target, files)
        verify_zip(target)
        whole = digest(target)
        pieces = parts(target)
        entries.append(
            {"archive": target.name, "sha256": whole, "parts": [p.name for p in pieces]}
        )
        print(target.name, sum(p.stat().st_size for p in pieces), flush=True)
    write_index(build, destination, manifest, entries)


def write_index(build, destination, manifest, entries):
    (destination / "archives.json").write_text(json.dumps(entries, indent=2) + "\n")
    instructions = [
        "# PRISM-AI для macOS на Apple Silicon",
        "",
        f"Сборка {build.name}, исходный коммит `{manifest['source_head']}`, схема БД {DATABASE_REVISION}, модели synthetic-v2-20261215.",
        "",
        "Для запуска достаточно PRISM-AI-macOS-arm64.zip. В нём уже есть локальные модели, OCR и текстовый кодировщик. Распакуйте архив и откройте PRISM-AI.app. Сборка подписана локально, без нотариального заверения Apple. macOS может ограничивать запуск загруженных приложений. Собственные ключи интеграций задаются отдельно.",
        "",
        "Проверьте скачанные файлы в Терминале из каталога загрузки командой `shasum -a 256 -c SHA256SUMS.txt`. Для отдельного архива используйте `shasum -a 256 ИМЯ_ФАЙЛА` и сравните результат с соответствующей строкой. В archives.json приведены хеши целых ZIP, в build-manifest.json — состав приложения.",
        "",
        "Дополнительные материалы для воспроизведения экспериментов распаковываются из корня отдельной чистой копии репозитория. Архивы содержат относительные пути и файлы .sha256. Не загружайте веса из непроверенных источников.",
        "",
        "- synthetic-v1 и synthetic-v2 содержат 200 000 и 400 000 синтетических заявок соответственно, связанные таблицы, разбиения и контрольные пары.",
        "- corpus-and-sources содержит 360 учебных резюме, разметку, конфигурации, сводные профили и реестр источников. За оригинальными сторонними наборами обращайтесь к издателям по ссылкам из data/sources/registry.yml.",
        "- weights-v1 и weights-v2 содержат итоговые веса и параметры моделей прогонов fresh-v1 и synthetic-v2-full, включая исследовательские варианты. Состояния оптимизатора для возобновления обучения исключены.",
        "- features-v1 и features-v2 содержат матрицы признаков и кэш эмбеддингов. Для извлечения скрытой папки .local используйте `ditto -x -k ИМЯ_ФАЙЛА .`.",
        "- model-registry содержит экспортированные модели этапов и прогнозы затрат и сроков. В репозитории ml/artifacts/approved указывает на synthetic-v2-20261215.",
        "- evaluation-v2 содержит результаты калибровки и сохранённые прогнозы для повторения расчётов K5 и сравнения 24 заявок. Для повторения сравнения распакуйте также synthetic-v2 и model-registry, затем выполните `./.venv/bin/python -m scripts.paired_review`. ",
        "- multilingual-e5-base содержит текстовый кодировщик intfloat/multilingual-e5-base и сведения о ревизии.",
        "",
        "Модели обучены на синтетических данных. Окончательное решение принимает специалист.",
    ]
    for row in entries:
        if len(row["parts"]) > 1:
            instructions.append(
                f"\nСкачайте все части {row['archive']} и объедините командой `cat {' '.join(row['parts'])} > {row['archive']}`. Сверьте SHA-256 получившегося ZIP с archives.json."
            )
    (destination / "RELEASE.md").write_text("\n".join(instructions) + "\n")
    paths = sorted(p for p in destination.iterdir() if p.name != "SHA256SUMS.txt")
    (destination / "SHA256SUMS.txt").write_text(
        "".join(f"{digest(p)}  {p.name}\n" for p in paths)
    )
    if any(p.stat().st_size > LIMIT for p in destination.iterdir()):
        raise ValueError("Asset exceeds the size limit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_id")
    args = parser.parse_args()
    if (
        Path.cwd() != ROOT
        or not args.build_id.replace("-", "").replace("_", "").isalnum()
    ):
        parser.error("Run in the project root with a release ID")
    build = Path("dist/releases") / args.build_id
    destination = Path("dist/github-release") / args.build_id
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(destination)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary) / "assets"
        staging.mkdir()
        package(build, staging)
        staging.rename(destination)
    print(destination)


if __name__ == "__main__":
    main()
