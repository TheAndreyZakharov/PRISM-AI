"""Render deterministic, local-only engineering resume fixtures."""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pymupdf
from docx import Document
from matplotlib import get_data_path
from PIL import Image

FORMATS = ("txt", "docx", "pdf", "scan")
FONT = Path(get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
FIXTURE_TIME = (2026, 12, 12, 0, 0, 0)


def render_docx(title: str, paragraphs: list[str]) -> bytes:
    document = Document()
    document.core_properties.author = "PRISM-AI synthetic corpus"
    document.core_properties.created = datetime(*FIXTURE_TIME)
    document.core_properties.modified = datetime(*FIXTURE_TIME)
    document.add_heading(title, 0)
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)

    original = BytesIO()
    document.save(original)
    result = BytesIO()
    with ZipFile(original) as source, ZipFile(result, "w") as target:
        for name in source.namelist():
            part = ZipInfo(name, date_time=FIXTURE_TIME)
            target.writestr(part, source.read(name), compress_type=ZIP_DEFLATED)
    return result.getvalue()


def render_pdf(title: str, paragraphs: list[str], angle: float | None) -> bytes:
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_font(fontname="resume", fontfile=str(FONT))
        title_room = page.insert_textbox(
            pymupdf.Rect(50, 50, page.rect.width - 50, 115),
            title,
            fontsize=18,
            fontname="resume",
        )
        body_room = page.insert_textbox(
            pymupdf.Rect(50, 130, page.rect.width - 50, page.rect.height - 50),
            "\n\n".join(paragraphs),
            fontsize=12,
            fontname="resume",
            lineheight=1.35,
        )
        if min(title_room, body_room) < 0:
            raise ValueError("Resume content exceeds the fixture's page.")
        if angle is None:
            pdf.subset_fonts()
            return pdf.tobytes(deflate=True, no_new_id=True)

        bitmap = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY, alpha=False)
        image = Image.frombytes("L", (bitmap.width, bitmap.height), bitmap.samples)
        if angle:
            image = image.rotate(
                angle, resample=Image.Resampling.BICUBIC, fillcolor=255
            )
        buffer = BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        with pymupdf.open() as scanned:
            image_page = scanned.new_page()
            image_page.insert_image(image_page.rect, stream=buffer.getvalue())
            return scanned.tobytes(deflate=True, no_new_id=True)


def render_resume(
    kind: str, title: str, paragraphs: list[str], ordinal: int
) -> tuple[str, bytes]:
    if kind == "txt":
        return ".txt", (title + "\n\n" + "\n\n".join(paragraphs) + "\n").encode()
    if kind == "docx":
        return ".docx", render_docx(title, paragraphs)
    if kind not in {"pdf", "scan"}:
        raise ValueError(f"Unsupported resume format: {kind}")
    angle = (ordinal % 3 - 1) * 0.7 if kind == "scan" else None
    return ".pdf", render_pdf(title, paragraphs, angle)
