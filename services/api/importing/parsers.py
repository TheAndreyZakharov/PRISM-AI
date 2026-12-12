"""Validate file formats and extract bounded, unconfirmed local import material."""

import csv
import math
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from typing import Literal
from unicodedata import category
from zipfile import BadZipFile, ZipFile

import pymupdf
from defusedxml.common import DefusedXmlException
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from services.api.importing.ocr import local_ocr

Kind = Literal["resume", "vacancy_table", "vacancy_text"]
MAX_FILE_BYTES = 20_000_000
MAX_BATCH_BYTES = 100_000_000
MAX_FILES = 20
MAX_PDF_PAGES = 30
MAX_PDF_PIXELS = 8_000_000
MAX_TEXT_CHARS = 200_000
MAX_ARCHIVE_ENTRIES = 1_000
MAX_ARCHIVE_BYTES = 80_000_000
MAX_ROWS = 500
MAX_COLUMNS = 60
MAX_CELL_CHARS = 30_000
PARSER_VERSION = "local-import-1"
MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
FORMATS = {
    "resume": {".pdf", ".docx", ".txt"},
    "vacancy_table": {".csv", ".xlsx"},
    "vacancy_text": {".txt"},
}
ZIP_ERRORS = (
    BadZipFile,
    DefusedXmlException,
    InvalidFileException,
    KeyError,
    OSError,
    PackageNotFoundError,
    RuntimeError,
    ValueError,
    XMLSyntaxError,
)


class ImportProblem(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def view(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


@dataclass(frozen=True)
class TextPage:
    number: int
    text: str
    method: Literal["text", "ocr"] = "text"
    confidence: int | None = None


@dataclass(frozen=True)
class TextDocument:
    pages: tuple[TextPage, ...]
    issues: tuple[dict[str, str], ...] = ()

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text)


@dataclass(frozen=True)
class TableDocument:
    columns: tuple[str, ...]
    rows: tuple[tuple[int, tuple[str, ...]], ...]


def assert_format(kind: Kind, name: str, media_type: str | None, data: bytes) -> str:
    extension = PurePosixPath(name).suffix.lower()
    if extension not in FORMATS[kind]:
        raise ImportProblem("unsupported_format", "Формат файла не поддерживается.")
    allowed_types = {"", "application/octet-stream", MEDIA_TYPES[extension]}
    if extension == ".csv":
        allowed_types.update({"text/plain", "application/vnd.ms-excel"})
    if (media_type or "").split(";", 1)[0].lower().strip() not in allowed_types:
        raise ImportProblem("wrong_media_type", "Тип файла не соответствует формату.")
    if not data:
        raise ImportProblem("empty_file", "Файл пуст.")
    if len(data) > MAX_FILE_BYTES:
        raise ImportProblem("file_too_large", "Размер файла превышает 20 МБ.")
    if extension in {".docx", ".xlsx"}:
        validate_office_archive(data, extension)
    elif extension == ".pdf" and not data.startswith(b"%PDF-"):
        raise ImportProblem("invalid_pdf", "Файл не содержит корректный заголовок PDF.")
    return extension


def validate_office_archive(data: bytes, extension: str) -> None:
    if data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ImportProblem(
            "encrypted_file", "Зашифрованный или устаревший файл Office."
        )
    expected = "word/document.xml" if extension == ".docx" else "xl/workbook.xml"
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > MAX_ARCHIVE_ENTRIES or (
                sum(member.file_size for member in members) > MAX_ARCHIVE_BYTES
            ):
                raise ImportProblem(
                    "archive_limit", "Внутренний размер документа слишком большой."
                )
            names = set()
            for member in members:
                filename = member.filename
                if (
                    not filename
                    or filename.startswith("/")
                    or "\\" in filename
                    or ":" in filename
                    or ".." in PurePosixPath(filename).parts
                    or member.orig_filename != filename
                    or filename in names
                ):
                    raise ImportProblem(
                        "invalid_archive", "Структура документа повреждена."
                    )
                if member.flag_bits & 1:
                    raise ImportProblem("encrypted_file", "Документ защищён паролем.")
                names.add(filename)
            if expected not in names or "[Content_Types].xml" not in names:
                raise ImportProblem(
                    "invalid_archive", "Внутренний формат документа не распознан."
                )
    except BadZipFile as error:
        raise ImportProblem(
            "invalid_archive", "Внутренний формат документа повреждён."
        ) from error


def decode_text(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1251")
        except UnicodeDecodeError as error:
            raise ImportProblem(
                "invalid_encoding", "Кодировка текста не распознана."
            ) from error
    if any(category(char) == "Cc" and char not in "\n\r\t" for char in text):
        raise ImportProblem("invalid_text", "Файл содержит двоичные данные.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _pdf(data: bytes) -> TextDocument:
    pages: list[TextPage] = []
    issues: list[dict[str, str]] = []
    ocr = None
    ocr_unavailable = False
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or document.is_encrypted:
                raise ImportProblem("encrypted_file", "PDF защищён паролем.")
            if document.is_repaired:
                raise ImportProblem("invalid_pdf", "Структура PDF повреждена.")
            if not 1 <= document.page_count <= MAX_PDF_PAGES:
                raise ImportProblem(
                    "page_limit", "В PDF должно быть от 1 до 30 страниц."
                )
            total_chars = 0
            for page in document:
                number = page.number + 1
                text = page.get_text(sort=True).strip()
                if text:
                    pages.append(TextPage(number, text))
                elif page.get_image_info() and not ocr_unavailable:
                    if ocr is None:
                        try:
                            ocr = local_ocr()
                        except (OSError, RuntimeError, ValueError):
                            ocr_unavailable = True
                            issues.append(
                                {
                                    "code": "ocr_unavailable",
                                    "message": "Русский и английский пакеты OCR недоступны.",
                                }
                            )
                            continue
                    width, height = page.rect.width, page.rect.height
                    if not (
                        math.isfinite(width)
                        and math.isfinite(height)
                        and min(width, height) > 0
                    ):
                        raise ImportProblem(
                            "invalid_pdf", "Размер страницы PDF не распознан."
                        )
                    zoom = min(2.8, math.sqrt(MAX_PDF_PIXELS / width / height))
                    zoom = min(zoom, 4000 / max(width, height))
                    image = page.get_pixmap(
                        matrix=pymupdf.Matrix(zoom, zoom),
                        colorspace=pymupdf.csGRAY,
                        annots=False,
                    )
                    pixels = image.samples
                    ocr.SetImageBytes(
                        pixels, image.width, image.height, 1, image.stride
                    )
                    ocr.SetSourceResolution(max(70, round(zoom * 72)))
                    if not ocr.Recognize(timeout=10_000):
                        issues.append(
                            {
                                "code": "ocr_incomplete",
                                "message": f"Распознавание страницы {number} прервано.",
                            }
                        )
                        continue
                    text = ocr.GetUTF8Text().strip()
                    pages.append(
                        TextPage(
                            number, text, "ocr", ocr.MeanTextConf() if text else None
                        )
                    )
                total_chars += len(text)
                if total_chars > MAX_TEXT_CHARS:
                    raise ImportProblem(
                        "text_limit", "Текст документа превышает допустимый объём."
                    )
    except (pymupdf.FileDataError, pymupdf.mupdf.FzErrorBase, OverflowError) as error:
        raise ImportProblem(
            "invalid_pdf", "PDF повреждён или не поддерживается."
        ) from error
    finally:
        if ocr is not None:
            ocr.End()
    return TextDocument(tuple(pages), tuple(issues))


def _docx(data: bytes) -> str:
    try:
        document = Document(BytesIO(data))
        blocks = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                blocks.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(blocks)
    except ZIP_ERRORS as error:
        raise ImportProblem("invalid_docx", "Документ DOCX повреждён.") from error


def _table(rows) -> TableDocument:
    header = None
    content = []
    for number, row in enumerate(rows, start=1):
        if number > MAX_ROWS + 1:
            raise ImportProblem("row_limit", f"Допускается до {MAX_ROWS} строк данных.")
        fields = [str(value).strip() if value is not None else "" for value in row]
        while fields and fields[-1] == "":
            fields.pop()
        if len(fields) > MAX_COLUMNS:
            raise ImportProblem(
                "column_limit", f"Допускается до {MAX_COLUMNS} колонок."
            )
        if any(len(value) > MAX_CELL_CHARS for value in fields):
            raise ImportProblem("cell_limit", "Слишком длинное значение ячейки.")
        if not fields:
            continue
        if header is None:
            header = tuple(fields)
            if "" in header or len({name.casefold() for name in header}) != len(header):
                raise ImportProblem(
                    "invalid_header",
                    "Названия колонок должны быть заполнены и уникальны.",
                )
        else:
            content.append((number, tuple(fields)))
    if header is None or not content:
        raise ImportProblem("empty_table", "В таблице нет строк данных.")
    return TableDocument(header, tuple(content))


def _csv(data: bytes) -> TableDocument:
    text = decode_text(data)
    sample = "\n".join(line for line in text.splitlines()[:10] if line.strip())
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        delimiter = max((",", ";", "\t"), key=sample.partition("\n")[0].count)
        return _read_csv(text, delimiter=delimiter)
    return _read_csv(text, dialect=dialect)


def _read_csv(text: str, **format_options) -> TableDocument:
    try:
        return _table(
            csv.reader(StringIO(text, newline=""), strict=True, **format_options)
        )
    except csv.Error as error:
        raise ImportProblem(
            "invalid_csv", "Проверьте разделитель и кавычки в CSV."
        ) from error


def _xlsx(data: bytes) -> TableDocument:
    try:
        workbook = load_workbook(
            BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
        try:
            sheet = workbook.worksheets[0]
            if (sheet.max_column or 0) > MAX_COLUMNS:
                raise ImportProblem(
                    "column_limit", f"Допускается до {MAX_COLUMNS} колонок."
                )
            sheet.reset_dimensions()
            rows = sheet.iter_rows(max_col=MAX_COLUMNS + 1, values_only=True)
            return _table(rows)
        finally:
            workbook.close()
    except ImportProblem:
        raise
    except (*ZIP_ERRORS, IndexError) as error:
        raise ImportProblem("invalid_xlsx", "Таблица XLSX повреждена.") from error


def parse_file(
    kind: Kind, name: str, media_type: str | None, data: bytes
) -> TextDocument | TableDocument:
    extension = assert_format(kind, name, media_type, data)
    if extension == ".csv":
        return _csv(data)
    if extension == ".xlsx":
        return _xlsx(data)
    if extension == ".pdf":
        document = _pdf(data)
    else:
        text = _docx(data) if extension == ".docx" else decode_text(data)
        document = TextDocument((TextPage(1, text.strip()),))
    if not document.text:
        if document.issues:
            issue = document.issues[0]
            raise ImportProblem(issue["code"], issue["message"])
        raise ImportProblem("no_text", "Из файла не удалось извлечь текст.")
    if len(document.text) > MAX_TEXT_CHARS:
        raise ImportProblem("text_limit", "Текст документа превышает допустимый объём.")
    return document
