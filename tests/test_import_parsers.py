from io import BytesIO
from zipfile import ZipFile

import pymupdf
import pytest
from docx import Document
from openpyxl import Workbook

from services.api.importing.ocr import PROJECT_TESSDATA, verify_language_packs
from services.api.importing.parsers import (
    MAX_PDF_PAGES,
    ImportProblem,
    TableDocument,
    TextDocument,
    parse_file,
)


def test_resume_text_formats_and_file_rejections():
    content = "Иван Тестов\nОпыт работы: инженер"
    assert (
        parse_file("resume", "test.txt", "text/plain", content.encode("cp1251")).text
        == content
    )

    word = Document()
    word.add_paragraph(content)
    word.add_table(rows=1, cols=2).rows[0].cells[0].text = "AutoCAD"
    stream = BytesIO()
    word.save(stream)
    parsed = parse_file(
        "resume", "test.DOCX", "application/octet-stream", stream.getvalue()
    )
    assert "Опыт работы: инженер" in parsed.text
    assert "AutoCAD" in parsed.text

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((60, 60), "Test engineer")
        text_pdf = pdf.tobytes()
        encrypted = pdf.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="fixture"
        )
    parsed = parse_file("resume", "test.pdf", "application/pdf", text_pdf)
    assert isinstance(parsed, TextDocument)
    assert parsed.pages[0].method == "text"
    assert parsed.text == "Test engineer"

    for name, data, code in (
        ("test.pdf", encrypted, "encrypted_file"),
        ("test.pdf", b"%PDF-1.4\n", "invalid_pdf"),
        ("test.pdf", b"incorrect", "invalid_pdf"),
        ("test.docx", b"incorrect", "invalid_archive"),
        ("test.txt", b"\x00abc", "invalid_text"),
        ("test.txt", b"\n  ", "no_text"),
        ("test.txt", b"", "empty_file"),
        ("test.exe", b"example", "unsupported_format"),
    ):
        with pytest.raises(ImportProblem) as error:
            parse_file("resume", name, None, data)
        assert error.value.code == code

    with pytest.raises(ImportProblem, match="соответствует"):
        parse_file("resume", "test.pdf", "text/plain", text_pdf)


def test_pdf_scan_uses_local_russian_and_english_ocr_and_limits_pages():
    verify_language_packs(PROJECT_TESSDATA)
    with pymupdf.open() as source:
        page = source.new_page()
        page.insert_font(
            fontname="FixtureCyrillic", fontbuffer=pymupdf.Font("cjk").buffer
        )
        page.insert_text(
            (60, 120), "Инженер тепловых сетей", fontsize=26, fontname="FixtureCyrillic"
        )
        page.insert_text((60, 180), "Mechanical engineer", fontsize=26)
        image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
        with pymupdf.open() as scan:
            page = scan.new_page()
            page.insert_image(page.rect, stream=image)
            data = scan.tobytes()
    result = parse_file("resume", "scan.pdf", None, data)
    assert isinstance(result, TextDocument)
    assert result.pages[0].number == 1
    assert result.pages[0].method == "ocr"
    assert result.pages[0].confidence is not None and result.pages[0].confidence > 60
    assert "Инженер" in result.text
    assert "Mechanical engineer" in result.text

    with pymupdf.open() as pdf:
        for _ in range(MAX_PDF_PAGES + 1):
            pdf.new_page()
        with pytest.raises(ImportProblem) as error:
            parse_file("resume", "large.pdf", None, pdf.tobytes())
    assert error.value.code == "page_limit"


def test_csv_xlsx_and_office_package_validation():
    result = parse_file(
        "vacancy_table",
        "roles.csv",
        "text/csv; charset=utf-8",
        'Код;Название\nA-1;"Инженер; проектировщик"\n\nB-1;Мастер'.encode(),
    )
    assert result == TableDocument(
        ("Код", "Название"),
        ((2, ("A-1", "Инженер; проектировщик")), (4, ("B-1", "Мастер"))),
    )

    workbook = Workbook()
    workbook.active.append(["Код", "Название"])
    workbook.active.append(["A-1", "Инженер"])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    result = parse_file("vacancy_table", "roles.xlsx", None, output.getvalue())
    assert result == TableDocument(("Код", "Название"), ((2, ("A-1", "Инженер")),))

    malformed = BytesIO()
    with ZipFile(malformed, "w") as archive:
        archive.writestr("[Content_Types].xml", "<types/>")
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("../outside", "fixture")
    with pytest.raises(ImportProblem) as error:
        parse_file("resume", "broken.docx", None, malformed.getvalue())
    assert error.value.code == "invalid_archive"
