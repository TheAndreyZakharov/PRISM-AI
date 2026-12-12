"""Acquire the verified LLVM OpenMP runtime into the project on Apple Silicon."""

import json
import platform
import shutil
import tarfile
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, encode, write_json

CONFIG = ROOT / "data/config/native_training_v1.yml"
NATIVE = ROOT / ".local/native/openmp"


def install() -> dict:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("This runtime receipt requires native Apple Silicon macOS.")
    config = read_yaml(CONFIG)["openmp"]
    checksum = config["archive_sha256"]
    source = f"https://ghcr.io/v2/{config['registry_repository']}/blobs/{checksum}"
    folder = ROOT / "downloads/native/libomp" / str(config["version"])
    archive = folder / f"{config['variant']}.tar.gz"
    folder.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        token_query = urlencode(
            {"scope": f"repository:{config['registry_repository']}:pull"}
        )
        with urlopen("https://ghcr.io/token?" + token_query, timeout=30) as response:
            token = json.load(response)["token"]
        request = Request(source, headers={"Authorization": "Bearer " + token})
        temporary = archive.with_suffix(".partial")
        with urlopen(request, timeout=60) as response, temporary.open("xb") as output:
            shutil.copyfileobj(response, output)
        if digest(temporary) != checksum:
            raise ValueError("The downloaded OpenMP archive failed its pinned SHA-256.")
        temporary.rename(archive)
    if digest(archive) != checksum:
        raise ValueError("The cached OpenMP archive failed its pinned SHA-256.")
    NATIVE.mkdir(parents=True, exist_ok=True)
    library = NATIVE / "libomp.dylib"
    with tarfile.open(archive, "r:gz") as bottle:
        member = bottle.getmember(config["archive_member"])
        if not member.isfile():
            raise ValueError("The OpenMP archive member is not a regular file.")
        contents = bottle.extractfile(member).read()
    if library.exists():
        if library.read_bytes() != contents:
            raise ValueError(
                "The project OpenMP library differs from the pinned archive."
            )
    else:
        with library.open("xb") as output:
            output.write(contents)
    record = {
        "platform": "macos-arm64",
        "macos": platform.mac_ver()[0],
        "version": str(config["version"]),
        "source": config["source"],
        "archive_path": archive.relative_to(ROOT).as_posix(),
        "archive_sha256": checksum,
        "library_path": library.relative_to(ROOT).as_posix(),
        "library_sha256": digest(library),
    }
    receipt = NATIVE / "manifest.json"
    if receipt.exists():
        if json.loads(receipt.read_text(encoding="utf-8")) != record:
            raise ValueError("The project OpenMP runtime receipt differs.")
    else:
        write_json(receipt, record)
    return record


if __name__ == "__main__":
    print(encode(install()))
