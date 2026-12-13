"""Render the same aggregate as CSV, a paginated PDF, or one chart page."""

import csv
from io import StringIO

import pymupdf

ROW_LIMIT = 24
STAGE_LABELS = {
    "new": "Новая",
    "screening": "Первичный отбор",
    "assessment": "Тест",
    "interview": "Интервью",
    "offer": "Оффер",
    "hired": "Выход",
    "rejected": "Отказ",
    "withdrawn": "Отозвана",
}


def _csv_cell(value):
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def csv_report(result) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(
        (
            "metric",
            "definition_version",
            "period_from",
            "period_until",
            "cutoff_at",
            "timezone",
            "data_origin",
            "dataset_version",
            "note",
        )
    )
    query = result["query"]
    writer.writerow(
        (
            query["metric"],
            result["definition_version"],
            query["from"],
            query["until"],
            query["cutoff_at"],
            result["timezone"],
            result["data_origin"],
            result["dataset_version"],
            _csv_cell(result.get("reason")),
        )
    )
    writer.writerow(
        (
            "group",
            "key",
            "value",
            "unit",
            "records",
            "denominator",
            "vacancy_id",
            "application_id",
            "stage",
        )
    )
    for row in result["series"]:
        writer.writerow(
            [
                _csv_cell(value)
                for value in (
                    row.get("group"),
                    row["key"],
                    row["value"],
                    row.get("unit", result["unit"]),
                    row["records"],
                    row.get("denominator", result["denominator"]),
                    row.get("vacancy_id"),
                    row.get("application_id"),
                    row.get("stage"),
                )
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def _display(value, unit):
    if value is None:
        return "—"
    if unit == "share":
        return f"{value * 100:.1f}%"
    suffix = {"RUB": " руб.", "days": " дн.", "percent": "%"}.get(unit, "")
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ") + suffix


def _chart_page(pdf, title, result, rows, page_number, page_count, application_numbers):
    page = pdf.new_page(width=842, height=max(595, 138 + len(rows) * 18.4))
    page.insert_font(fontname="PrismFont", fontbuffer=pymupdf.Font("cjk").buffer)
    ink, muted, accent = (0.10, 0.19, 0.16), (0.33, 0.42, 0.37), (0.20, 0.42, 0.33)
    scales = {}
    for row in rows:
        unit = row.get("unit", result["unit"])
        scales[unit] = max(scales.get(unit, 0), abs(row["value"] or 0))
    query = result["query"]
    page.insert_text(
        (40, 48), title[:106], fontsize=20, fontname="PrismFont", color=ink
    )
    origin = result["data_origin"]
    context = {
        "synthetic": "Синтетическая оценка",
        "benchmark": "Сравнительный набор",
        "scenario": "Сценарный расчёт",
    }.get(origin, f"Локальный профиль · {query['from']} — {query['until']}")
    page.insert_text(
        (40, 73),
        f"{context} · Число записей: {result['records']} · {result['definition_version']}",
        fontsize=10,
        fontname="PrismFont",
        color=muted,
    )
    page.insert_text(
        (40, 90),
        (
            f"Срез: {query['cutoff_at']} · {result['timezone']} · "
            if origin == "local"
            else ""
        )
        + f"стр. {page_number} / {page_count}",
        fontsize=10,
        fontname="PrismFont",
        color=muted,
    )
    if result["dataset_version"]:
        page.insert_text(
            (40, 104),
            (result.get("reason") or f"Данные {result['dataset_version']}").split(
                ". ", 1
            )[0][:120],
            fontsize=9,
            fontname="PrismFont",
            color=muted,
        )
    if not rows:
        page.insert_text(
            (40, 130),
            (result.get("reason") or "Данных для отчёта пока нет.")[:115],
            fontsize=12,
            fontname="PrismFont",
            color=ink,
        )
    for index, row in enumerate(rows):
        y = 118 + index * 18.4
        application_id = row.get("application_id")
        number = application_numbers.get(application_id)
        key = STAGE_LABELS.get(row["key"], row["key"])
        if application_id and application_id == row["key"]:
            key = STAGE_LABELS.get(row.get("stage"), row.get("stage"))
        text = " · ".join(
            filter(
                None,
                (
                    row.get("vacancy_title"),
                    f"Заявка {number}" if number else row.get("group"),
                    key,
                ),
            )
        )
        page.insert_text(
            (40, y), text[:60], fontsize=9, fontname="PrismFont", color=ink
        )
        value = row["value"]
        unit = row.get("unit", result["unit"])
        if value:
            length = abs(value) / (scales[unit] or 1) * 172
            start, end = (560, 560 + length) if value > 0 else (560 - length, 560)
            page.draw_rect(
                pymupdf.Rect(start, y - 7, end, y - 1), color=None, fill=accent
            )
        label = f"{_display(value, unit)} · n={row['records']}"
        page.insert_text((737, y), label, fontsize=9, fontname="PrismFont", color=ink)
    return page


def image_report(
    result, name: str, kind: str, page_index: int, *, whole_png=False
) -> bytes:
    rows = result["series"]
    applications = dict.fromkeys(
        row["application_id"] for row in rows if row.get("application_id")
    )
    application_numbers = {key: number for number, key in enumerate(applications, 1)}
    limit = max(ROW_LIMIT, len(rows)) if whole_png and kind == "png" else ROW_LIMIT
    count = max(1, (len(rows) + limit - 1) // limit)
    with pymupdf.open() as pdf:
        if kind == "png":
            index = min(page_index, count - 1)
            page = _chart_page(
                pdf,
                name,
                result,
                rows[index * limit : (index + 1) * limit],
                index + 1,
                count,
                application_numbers,
            )
            return page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes(
                "png"
            )
        for index in range(count):
            _chart_page(
                pdf,
                name,
                result,
                rows[index * ROW_LIMIT : (index + 1) * ROW_LIMIT],
                index + 1,
                count,
                application_numbers,
            )
        return pdf.tobytes(garbage=4, deflate=True)
