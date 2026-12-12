"""Local Tesseract with two pinned language packs."""

import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from tesserocr import OEM, PSM, PyTessBaseAPI

TESSDATA_VERSION = "4.1.0"
TESSDATA_SOURCE = (
    f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{TESSDATA_VERSION}"
)
LANGUAGE_PACKS = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",  # pragma: allowlist secret
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",  # pragma: allowlist secret
}
PROJECT_TESSDATA = (
    Path(__file__).resolve().parents[3]
    / "downloads"
    / "native"
    / "tesseract"
    / f"tessdata-fast-{TESSDATA_VERSION}"
)
MAX_PACK_BYTES = 8_000_000


def verify_language_packs(directory: Path) -> None:
    for language, expected in LANGUAGE_PACKS.items():
        path = directory / f"{language}.traineddata"
        with path.open("rb") as stream:
            actual = sha256(stream.read(MAX_PACK_BYTES + 1)).hexdigest()
        if actual != expected:
            raise ValueError(f"Invalid Tesseract language pack: {language}")


def install_language_packs() -> None:
    PROJECT_TESSDATA.mkdir(parents=True, exist_ok=True)
    for language, expected in LANGUAGE_PACKS.items():
        filename = f"{language}.traineddata"
        destination = PROJECT_TESSDATA / filename
        if destination.exists():
            continue
        with urlopen(f"{TESSDATA_SOURCE}/{filename}", timeout=30) as response:
            data = response.read(MAX_PACK_BYTES + 1)
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Invalid downloaded Tesseract language pack: {language}")
        with NamedTemporaryFile(dir=PROJECT_TESSDATA, delete=False) as output:
            temporary = Path(output.name)
            try:
                output.write(data)
                output.flush()
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
    verify_language_packs(PROJECT_TESSDATA)


def local_ocr() -> PyTessBaseAPI:
    directory = Path(os.environ.get("PRISM_TESSDATA_DIR", PROJECT_TESSDATA))
    verify_language_packs(directory)
    return PyTessBaseAPI(
        path=str(directory), lang="rus+eng", oem=OEM.LSTM_ONLY, psm=PSM.AUTO
    )


if __name__ == "__main__":
    install_language_packs()
