#!/usr/bin/env python3
"""Build GUAP-palette section icons and additional explanatory GIFs."""

from __future__ import annotations

import io
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from build_presentation_assets import (
    ANIMATIONS,
    PHOTOS,
    ROOT,
    STAGE_RU,
    STAGES,
    THEME,
    get_font,
    load_sources,
)
from build_presentation_assets import setup as configure_theme
from matplotlib.patches import Arc, Circle, FancyBboxPatch
from PIL import Image, ImageDraw, ImageFont

GUAP_BLUE = "#005AAA"
GUAP_PURPLE = "#AB3A8D"
GUAP_RED = "#E4003A"
ICON_STROKE = 4.2
W, H = 1280, 720
LIGHT_VARIANT = False

ICONS = [
    ("01-strategy", "Стратегия и УЧР"),
    ("02-company", "Организация"),
    ("03-labor-market", "Рынок труда"),
    ("04-recruitment", "Процесс найма"),
    ("05-synthetic-data", "Данные"),
    ("06-models", "Модели"),
    ("07-evaluation", "Оценка моделей"),
    ("08-factors", "Факторы"),
    ("09-risks", "Риски"),
    ("10-law-privacy", "Право и данные"),
    ("11-finance", "Затраты и эффект"),
    ("12-change", "Внедрение и изменения"),
    ("13-kpi", "Показатели"),
    ("14-dissertation", "Диссертация"),
]


def mix_hex(a: str, b: str, amount: float) -> str:
    amount = max(0.0, min(1.0, amount))
    aa = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    bb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(aa, bb))


def build_icon(name: str, label: str) -> tuple[Image.Image, str]:
    fig, ax = plt.subplots(figsize=(4.25, 4.25), dpi=128)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(0, 100)
    ax.set_ylim(100, 0)
    ax.set_aspect("equal")
    ax.axis("off")

    def color(x: float, red: bool = False) -> str:
        if red:
            return GUAP_RED
        return mix_hex(GUAP_BLUE, GUAP_PURPLE, x / 100)

    def line(x1, y1, x2, y2, width=4.5, red=False):
        ax.plot(
            [x1, x2],
            [y1, y2],
            color=color((x1 + x2) / 2, red),
            linewidth=ICON_STROKE,
            solid_capstyle="round",
            zorder=2,
        )

    def path(points, width=4.5, red=False):
        for p1, p2 in zip(points, points[1:]):
            line(*p1, *p2, width=width, red=red)

    def arc(cx, cy, r, start, end, width=4.5, red=False):
        ax.add_patch(
            Arc(
                (cx, cy),
                2 * r,
                2 * r,
                theta1=start,
                theta2=end,
                color=color(cx, red),
                linewidth=ICON_STROKE,
                capstyle="round",
                zorder=2,
            )
        )

    def box(x, y, w, h, radius=4, width=4.5, red=False):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle=f"round,pad=0,rounding_size={radius}",
                fill=False,
                edgecolor=color(x + w / 2, red),
                linewidth=ICON_STROKE,
                zorder=2,
            )
        )

    def node(x, y, r=4, red=False):
        c = color(x, red)
        ax.add_patch(
            Circle(
                (x, y),
                r,
                facecolor="white",
                edgecolor=c,
                linewidth=ICON_STROKE,
                zorder=4,
            )
        )

    if name.startswith("01-"):
        arc(51, 52, 30, 18, 334, 5)
        arc(51, 52, 30, 350, 360, 5)
        line(51, 52, 69, 32, 5)
        path([(63, 32), (69, 32), (69, 38)], 4)
        node(32, 47, 5)
        node(43, 47, 5, True)
        path([(25, 68), (28, 60), (36, 57), (44, 60), (47, 68)], 4)
        line(51, 52, 51, 21, 3)
    elif name.startswith("02-"):
        path([(18, 78), (18, 39), (48, 39), (48, 78)], 5)
        path([(52, 78), (52, 24), (82, 24), (82, 78)], 5)
        line(14, 79, 86, 79, 5)
        for x in (27, 39, 61, 73):
            for y in (36, 49, 62):
                ax.add_patch(
                    Circle((x, y), 2.1, facecolor=color(x), edgecolor="none", zorder=3)
                )
        line(57, 42, 77, 42, 2.8, True)
    elif name.startswith("03-"):
        arc(41, 41, 26, 24, 326, 5.2)
        path([(58, 59), (77, 78)], 6)
        line(30, 49, 30, 38, 4)
        line(41, 49, 41, 30, 4)
        line(52, 49, 52, 35, 4)
        node(30, 38, 2.5, True)
    elif name.startswith("04-"):
        for x in (27, 50, 73):
            node(x, 23, 5)
            path([(x - 9, 43), (x - 7, 34), (x, 31), (x + 7, 34), (x + 9, 43)], 4)
        line(27, 47, 50, 59, 4)
        line(73, 47, 50, 59, 4)
        path([(36, 58), (64, 58), (59, 75), (41, 75), (36, 58)], 4.5)
        line(46, 80, 54, 80, 4, True)
    elif name.startswith("05-"):
        arc(50, 31, 27, 8, 172, 4.5)
        arc(50, 31, 27, 190, 352, 4.5)
        arc(50, 48, 27, 8, 172, 4.5)
        arc(50, 48, 27, 190, 352, 4.5)
        arc(50, 65, 27, 8, 172, 4.5)
        arc(50, 65, 27, 190, 352, 4.5)
        path([(23, 31), (23, 48), (23, 65)], 3.4)
        path([(77, 31), (77, 48), (77, 65)], 3.4)
        node(77, 48, 4, True)
    elif name.startswith("06-"):
        layers = [
            [(22, 28), (22, 50), (22, 72)],
            [(50, 22), (50, 39), (50, 61), (50, 78)],
            [(78, 32), (78, 50), (78, 68)],
        ]
        for left, right in zip(layers, layers[1:]):
            for a in left:
                for b in right:
                    line(*a, *b, width=2.2)
        for layer in layers:
            for x, y in layer:
                node(x, y, 4.2, red=(x == 78 and y == 50))
    elif name.startswith("07-"):
        arc(50, 52, 30, 198, 342, 5)
        for deg in (205, 225, 245, 270, 295, 315, 335):
            rad = math.radians(deg)
            line(
                50 + 24 * math.cos(rad),
                52 + 24 * math.sin(rad),
                50 + 30 * math.cos(rad),
                52 + 30 * math.sin(rad),
                3,
            )
        line(50, 52, 69, 35, 5, True)
        node(50, 52, 4)
        path([(28, 75), (72, 75)], 4)
    elif name.startswith("08-"):
        for y, pos in ((31, 39), (50, 64), (69, 48)):
            line(20, y, pos - 5, y)
            line(pos + 5, y, 81, y)
            node(pos, y, 6, red=(y == 50))
        line(20, 20, 80, 20)
        line(20, 80, 80, 80)
    elif name.startswith("09-"):
        path(
            [
                (50, 15),
                (77, 25),
                (74, 53),
                (64, 70),
                (50, 84),
                (36, 70),
                (26, 53),
                (23, 25),
                (50, 15),
            ]
        )
        line(50, 34, 50, 54, red=True)
        node(50, 67, 2.8, red=True)
    elif name.startswith("10-"):
        path([(28, 16), (61, 16), (74, 29), (74, 77), (28, 77), (28, 16)])
        path([(61, 16), (61, 29), (74, 29)])
        for y in (43, 52, 61):
            line(36, y, 53, y)
        arc(62, 58, 9, 180, 360)
        box(53, 58, 18, 15, 3)
        node(62, 65, 1.7, red=True)
    elif name.startswith("11-"):
        arc(34, 54, 19, 25, 335)
        line(21, 48, 47, 48)
        line(23, 58, 45, 58)
        line(26, 67, 42, 67)
        path([(49, 69), (59, 58), (68, 62), (82, 35)])
        path([(72, 35), (82, 35), (82, 45)])
        node(59, 58, 3.5, red=True)
    elif name.startswith("12-"):
        path(
            [
                (21, 70),
                (33, 70),
                (33, 50),
                (50, 50),
                (50, 31),
                (67, 31),
                (67, 19),
                (81, 19),
            ]
        )
        for x, y in ((21, 70), (33, 50), (50, 31), (67, 19), (81, 19)):
            node(x, y, 4.5, red=(x == 50))
        line(26, 83, 75, 83)
    elif name.startswith("13-"):
        box(17, 20, 66, 60, 8)
        arc(34, 42, 10, 210, 510)
        path([(34, 42), (40, 35)], red=True)
        for i, height in enumerate((20, 31, 39)):
            x = 51 + i * 11
            path([(x, 68), (x, 68 - height)])
            line(x - 3, 68, x + 3, 68)
        line(27, 70, 44, 70)
    elif name.startswith("14-"):
        path([(50, 24), (19, 18), (19, 76), (50, 83), (81, 76), (81, 18), (50, 24)])
        path([(50, 24), (50, 82)])
        path([(27, 34), (42, 37)])
        path([(27, 47), (42, 50)])
        path([(58, 37), (73, 34)])
        path([(58, 50), (73, 47)])
        path([(64, 64), (72, 56), (79, 63)], red=True)
    else:
        raise ValueError(f"Unknown section icon: {name}")

    stream = io.BytesIO()
    svg_stream = io.StringIO()
    fig.savefig(
        stream, format="png", dpi=128, facecolor="white", bbox_inches=None, pad_inches=0
    )
    fig.savefig(
        svg_stream, format="svg", facecolor="white", bbox_inches=None, pad_inches=0
    )
    plt.close(fig)
    stream.seek(0)
    svg = "\n".join(line.rstrip() for line in svg_stream.getvalue().splitlines()) + "\n"
    return Image.open(stream).convert("RGB").copy(), svg


def write_icon_svg(name: str, svg: str) -> None:
    (PHOTOS / f"section-icon-{name}.svg").write_text(svg)


def save_icon_gif(image: Image.Image, target: Path) -> None:
    frames = []
    image = image.resize((512, 512), Image.Resampling.LANCZOS)
    for index in range(13):
        progress = (index + 1) / 13
        frame = Image.new("RGB", image.size, "white")
        reveal = image.crop((0, 0, round(image.width * progress), image.height))
        frame.paste(reveal, (0, 0))
        draw = ImageDraw.Draw(frame)
        if index < 12:
            x = round(image.width * progress)
            draw.line(
                (x, 38, x, 474),
                fill=GUAP_BLUE if progress < 0.5 else GUAP_PURPLE,
                width=2,
            )
        frames.append(frame)
    frames.extend([frames[-1]] * 4)
    frames[0].save(
        target,
        save_all=True,
        append_images=frames[1:],
        duration=75,
        loop=0,
        optimize=True,
    )


def make_icon_collection() -> None:
    tiles: list[tuple[str, Image.Image]] = []
    for name, label in ICONS:
        image, svg = build_icon(name, label)
        image.save(PHOTOS / f"section-icon-{name}.png", optimize=True)
        write_icon_svg(name, svg)
        save_icon_gif(image, ANIMATIONS / f"section-icon-{name}.gif")
        tiles.append((label, image))

    cell_w, cell_h, cols = 360, 375, 4
    rows = math.ceil(len(tiles) / cols)
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h + 120), "white")
    draw = ImageDraw.Draw(sheet)
    title_font, label_font = brand_font(42, bold=True), brand_font(22)
    draw.text(
        (48, 32),
        "Темы диссертации · набор иконок в палитре ГУАП",
        font=title_font,
        fill="#1B2430",
    )
    for i, (label, icon) in enumerate(tiles):
        row, col = divmod(i, cols)
        left = col * cell_w
        top = row * cell_h + 95
        sheet.paste(icon.resize((250, 250), Image.Resampling.LANCZOS), (left + 55, top))
        draw.text((left + 24, top + 270), label, font=label_font, fill="#1B2430")
    sheet.save(PHOTOS / "section-icons-overview.png", optimize=True)


def draw_text_center(draw: ImageDraw.ImageDraw, xy, text: str, font, fill) -> None:
    box = draw.multiline_textbbox((0, 0), text, font=font, align="center", spacing=5)
    w = box[2] - box[0]
    draw.multiline_text(
        (xy[0] - w / 2, xy[1]), text, font=font, fill=fill, align="center", spacing=5
    )


def brand_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = Path(
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
        if bold
        else "/System/Library/Fonts/Supplemental/Arial.ttf"
    )
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return get_font(size)


def frame_base(
    title: str, subtitle: str = ""
) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W, H), THEME["bg"])
    draw = ImageDraw.Draw(image)
    draw.text((58, 42), title, font=get_font(38), fill=THEME["text"])
    if subtitle:
        draw.text((62, 98), subtitle, font=get_font(19), fill=THEME["muted"])
    return image, draw


def save_gif(frames: list[Image.Image], path: Path, duration: int = 260) -> None:
    if not frames:
        return
    if LIGHT_VARIANT:
        path = path.with_name(f"{path.stem}-light{path.suffix}")
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=duration,
        loop=0,
        optimize=True,
    )


def make_dataset_animation(profile: dict) -> None:
    counts = profile["partition_counts"]
    splits = [
        ("Обучение", counts["train"]["applications"], THEME["copper"]),
        ("Выбор", counts["validation_select"]["applications"], THEME["mint"]),
        ("Калибровка", counts["validation_calibration"]["applications"], THEME["blue"]),
        ("Тест", counts["test"]["applications"], "#B87978"),
    ]
    frames = []
    for step in range(13):
        image, draw = frame_base(
            "Сбор и разбиение synthetic-v2",
            "Визуальная схема объёма, без привязки к времени сборки",
        )
        total = 400_000
        completed = round(total * step / 12)
        x0, y0, total_width, bar_h = 100, 285, 1080, 72
        draw.rounded_rectangle(
            (x0, y0, x0 + total_width, y0 + bar_h),
            radius=18,
            fill=THEME["panel"],
            outline=THEME["grid"],
            width=2,
        )
        done_width = round(total_width * completed / total)
        if done_width:
            draw.rounded_rectangle(
                (x0, y0, x0 + done_width, y0 + bar_h), radius=18, fill=THEME["copper"]
            )
        draw.text(
            (100, 205),
            f"{completed:,} / 400,000 заявок".replace(",", " "),
            font=get_font(34),
            fill=THEME["text"],
        )
        draw.text(
            (100, 395),
            "После формирования данные разделяются на независимые части:",
            font=get_font(20),
            fill=THEME["muted"],
        )
        if step >= 7:
            seg_x = x0
            for label, value, color in splits:
                seg = round(total_width * value / total)
                draw.rectangle((seg_x, 480, seg_x + seg, 545), fill=color)
                seg_x += seg
            for i, (label, value, color) in enumerate(splits):
                col, row = i % 2, i // 2
                x, y = 110 + col * 515, 590 + row * 52
                draw.rounded_rectangle((x, y + 5, x + 22, y + 27), radius=4, fill=color)
                draw.text(
                    (x + 38, y),
                    f"{label}: {value:,}".replace(",", " "),
                    font=get_font(19),
                    fill=THEME["text"],
                )
        else:
            draw.text(
                (100, 488),
                "Ролевые сценарии: монтаж · проектирование · закупки · продажи · сервис · подбор оборудования",
                font=get_font(18),
                fill=THEME["muted"],
            )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "synthetic-dataset-build-and-split.gif", 130)


def make_family_comparison_animation(comparison: dict[str, float]) -> None:
    names = {
        "ft_transformer": "FT-Transformer",
        "mlp": "MLP",
        "lightgbm": "LightGBM",
        "multitask_ft_transformer": "MTL FT-Transformer",
        "xgboost": "XGBoost",
        "random_forest": "Random Forest",
        "catboost": "CatBoost",
        "linear": "Linear",
        "dummy": "Dummy",
    }
    items = sorted(comparison.items(), key=lambda item: item[1])
    frames = []
    x_left, x_right = 505, 1120
    low, high = 0.06, 0.18
    for visible in range(1, len(items) + 1):
        image, draw = frame_base(
            "Сравнение семейств моделей",
            "Средняя Q MAE на validation_select · меньшее значение лучше",
        )
        for j, (family, value) in enumerate(items[:visible]):
            y = 205 + j * 48
            draw.text(
                (80, y + 2),
                names.get(family, family),
                font=get_font(20),
                fill=THEME["text"],
            )
            draw.rounded_rectangle(
                (x_left, y, x_right, y + 26), radius=11, fill=THEME["panel"]
            )
            width = round((value - low) / (high - low) * (x_right - x_left))
            color = (
                THEME["copper"]
                if family == "ft_transformer"
                else THEME["mint"]
                if value < 0.09
                else THEME["blue"]
            )
            draw.rounded_rectangle(
                (x_left, y, x_left + width, y + 26), radius=11, fill=color
            )
            draw.text(
                (x_left + width + 14, y - 2),
                f"{value:.3f}",
                font=get_font(17),
                fill=THEME["text"],
            )
        draw.text(
            (82, 656),
            "Одна общая метрика для сопоставления; тестовые показатели финальной модели — отдельно.",
            font=get_font(16),
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "model-family-validation-comparison.gif", 340)


def make_test_metrics_animation(test: dict[str, dict]) -> None:
    frames = []
    for visible in range(1, 6):
        image, draw = frame_base(
            "Результат на тестовой выборке",
            "Замороженная модель · синтетические данные · значения раскрываются по этапам",
        )
        panels = [
            ("Удержание R12 · AUC", "r12_auc", 0.75, 0.88, THEME["copper"]),
            ("Адаптация A · AUC", "a_auc", 0.78, 0.88, THEME["mint"]),
            ("Качество Q · MAE", "q_mae", 0.075, 0.092, THEME["blue"]),
        ]
        for panel_index, (label, key, low, high, color) in enumerate(panels):
            x0, y0, panel_w, panel_h = 70 + panel_index * 400, 205, 350, 360
            draw.text((x0, y0 - 50), label, font=get_font(19), fill=THEME["text"])
            draw.line(
                (x0, y0 + panel_h, x0 + panel_w, y0 + panel_h),
                fill=THEME["grid"],
                width=2,
            )
            points = []
            for i, stage in enumerate(STAGES[:visible]):
                value = test[stage][key]
                px = x0 + i * (panel_w / 4)
                py = y0 + panel_h - (value - low) / (high - low) * panel_h
                points.append((px, py))
            if len(points) > 1:
                draw.line(points, fill=color, width=5, joint="curve")
            for i, point in enumerate(points):
                draw.ellipse(
                    (point[0] - 8, point[1] - 8, point[0] + 8, point[1] + 8), fill=color
                )
                draw.text(
                    (point[0] - 24, point[1] - 34),
                    f"{test[STAGES[i]][key]:.3f}",
                    font=get_font(15),
                    fill=THEME["text"],
                )
                draw_text_center(
                    draw,
                    (point[0], y0 + panel_h + 18),
                    STAGE_RU[i],
                    get_font(14),
                    THEME["muted"],
                )
        draw.text(
            (70, 650),
            "Метрики на synthetic-v2 не переносятся автоматически на реальных кандидатов.",
            font=get_font(16),
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "test-results-across-stages.gif", 520)


def make_factor_animation(factors: dict) -> None:
    shap = factors["frozen_model_stage_shap"]
    choices = [
        ("qualification_score", "Квалификация", THEME["copper"]),
        ("skill_score", "Навыки", THEME["mint"]),
        ("experience_score", "Опыт", THEME["blue"]),
    ]
    frames = []
    for visible in range(1, 6):
        image, draw = frame_base(
            "Факторы в прогнозе качества Q",
            "Средний абсолютный SHAP на каждом этапе · раскрытие по этапам",
        )
        for j, (key, label, color) in enumerate(choices):
            y = 205 + j * 125
            draw.text((80, y + 10), label, font=get_font(22), fill=THEME["text"])
            for i, stage in enumerate(STAGES[:visible]):
                value = shap[stage][key]["mean_abs_shap_q"]
                x = 410 + i * 155
                bar_w = round(value / 0.26 * 118)
                draw.rounded_rectangle(
                    (x, y, x + 118, y + 48), radius=12, fill=THEME["panel"]
                )
                draw.rounded_rectangle((x, y, x + bar_w, y + 48), radius=12, fill=color)
                draw.text(
                    (x, y + 59), f"{value:.3f}", font=get_font(15), fill=THEME["text"]
                )
                draw_text_center(
                    draw, (x + 59, 545), STAGE_RU[i], get_font(14), THEME["muted"]
                )
        draw.text(
            (80, 640),
            "SHAP показывает поведение модели, не причинное влияние признака.",
            font=get_font(17),
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 5)
    save_gif(frames, ANIMATIONS / "factor-importance-by-stage.gif", 460)


def make_lifecycle_animation() -> None:
    stages = [
        "Кадровая\nпотребность",
        "Вакансия",
        "Поиск и\nотбор",
        "Найм",
        "Адаптация",
        "Оценка\n12 месяцев",
    ]
    details = [
        "роль и\nкомпетенции",
        "критерии и\nусловия",
        "свидетельства\nкандидата",
        "решение\nспециалиста",
        "поддержка входа\nв роль",
        "долгосрочный\nрезультат",
    ]
    frames = []
    for active in range(len(stages)):
        image, draw = frame_base(
            "Цикл обеспечения человеческими ресурсами",
            "От планирования потребности до оценки долгосрочного результата",
        )
        x0, gap, boxw, y = 55, 24, 184, 280
        for i, (stage, detail) in enumerate(zip(stages, details)):
            x = x0 + i * (boxw + gap)
            col = THEME["copper"] if i == active else THEME["grid"]
            fill = THEME["panel2"] if i == active else THEME["panel"]
            draw.rounded_rectangle(
                (x, y, x + boxw, y + 205),
                radius=18,
                fill=fill,
                outline=col,
                width=4 if i == active else 2,
            )
            draw.ellipse(
                (x + 18, y + 20, x + 52, y + 54),
                fill=THEME["mint"] if i <= active else THEME["grid"],
            )
            draw.text((x + 27, y + 24), str(i + 1), font=get_font(18), fill=THEME["bg"])
            draw.multiline_text(
                (x + 16, y + 74),
                stage,
                font=get_font(21),
                fill=THEME["text"],
                spacing=3,
            )
            draw.multiline_text(
                (x + 16, y + 143),
                detail,
                font=get_font(15),
                fill=THEME["muted"],
                spacing=3,
            )
            if i < len(stages) - 1:
                draw.line(
                    (x + boxw + 4, y + 102, x + boxw + gap - 3, y + 102),
                    fill=THEME["mint"],
                    width=3,
                )
                draw.polygon(
                    [
                        (x + boxw + gap - 3, y + 102),
                        (x + boxw + gap - 13, y + 96),
                        (x + boxw + gap - 13, y + 108),
                    ],
                    fill=THEME["mint"],
                )
        draw.rounded_rectangle(
            (155, 555, 1125, 638),
            radius=18,
            fill=THEME["panel"],
            outline=THEME["grid"],
            width=2,
        )
        draw_text_center(
            draw,
            (640, 580),
            "Результат каждого этапа уточняет следующий управленческий шаг",
            get_font(19),
            THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "human-resources-lifecycle.gif", 590)


def make_risk_controls_animation() -> None:
    risks = [
        ("Персональные данные", "доступ по роли", "журналирование и пересмотр доступа"),
        (
            "Неопределённость модели",
            "проверка человеком",
            "валидация и контроль качества",
        ),
        ("Сопротивление изменениям", "обучение и поддержка", "обратная связь команды"),
    ]
    frames = []
    for active in range(4):
        image, draw = frame_base(
            "Риск → мера → контроль",
            "Пример структуры управления рисками для плана внедрения; оценка вероятности здесь не задаётся",
        )
        for i, (risk, action, control) in enumerate(risks):
            y = 200 + i * 145
            col = THEME["copper"] if i == active - 1 and active > 0 else THEME["grid"]
            draw.rounded_rectangle(
                (72, y, 355, y + 88),
                radius=16,
                fill=THEME["panel"],
                outline=col,
                width=3,
            )
            draw.text((94, y + 27), risk, font=get_font(18), fill=THEME["text"])
            if active >= 2:
                draw.line((365, y + 44, 440, y + 44), fill=THEME["mint"], width=4)
                draw.polygon(
                    [(440, y + 44), (427, y + 36), (427, y + 52)], fill=THEME["mint"]
                )
                draw.rounded_rectangle(
                    (450, y, 775, y + 88),
                    radius=16,
                    fill=THEME["panel2"],
                    outline=THEME["mint"],
                    width=2,
                )
                draw.text((472, y + 27), action, font=get_font(18), fill=THEME["text"])
            if active >= 3:
                draw.line((785, y + 44, 860, y + 44), fill=THEME["mint"], width=4)
                draw.polygon(
                    [(860, y + 44), (847, y + 36), (847, y + 52)], fill=THEME["mint"]
                )
                draw.rounded_rectangle(
                    (870, y, 1200, y + 88),
                    radius=16,
                    fill=THEME["panel"],
                    outline=THEME["blue"],
                    width=2,
                )
                draw.text((890, y + 27), control, font=get_font(17), fill=THEME["text"])
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "risk-control-loop.gif", 600)


def make_finance_animation() -> None:
    frames = []
    steps = ["Структура затрат", "Измеряемая экономия времени", "Сценарный эффект"]
    for active in range(3):
        image, draw = frame_base(
            "Ориентировочная оценка эффективности",
            "Показываем логику расчёта, не выдумывая отсутствующие финансовые данные",
        )
        cards = [
            ("Затраты", "внедрение +\nподдержка"),
            ("Эффект", "сэкономленное время\n× стоимость времени"),
            ("Итог", "сценарная оценка\nи допущения"),
        ]
        for i, (title, desc) in enumerate(cards):
            x, y, w, h = 100 + i * 385, 260, 330, 205
            outline = THEME["copper"] if i == active else THEME["grid"]
            draw.rounded_rectangle(
                (x, y, x + w, y + h),
                radius=22,
                fill=THEME["panel"],
                outline=outline,
                width=4 if i == active else 2,
            )
            draw.text(
                (x + 25, y + 28), f"0{i + 1}", font=get_font(19), fill=THEME["mint"]
            )
            draw.text((x + 25, y + 72), title, font=get_font(24), fill=THEME["text"])
            draw.multiline_text(
                (x + 25, y + 124),
                desc,
                font=get_font(18),
                fill=THEME["muted"],
                spacing=4,
            )
            if i < 2:
                draw.line(
                    (x + w + 10, y + 103, x + w + 49, y + 103),
                    fill=THEME["mint"],
                    width=4,
                )
                draw.polygon(
                    [
                        (x + w + 49, y + 103),
                        (x + w + 37, y + 96),
                        (x + w + 37, y + 110),
                    ],
                    fill=THEME["mint"],
                )
        draw.text(
            (100, 555),
            f"Шаг {active + 1}: {steps[active]}",
            font=get_font(21),
            fill=THEME["copper"],
        )
        draw.text(
            (100, 615),
            "Подставлять только подтверждённые исходные значения; явно помечать сценарии и допущения.",
            font=get_font(16),
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "cost-effectiveness-logic.gif", 700)


def make_implementation_animation() -> None:
    labels = ["Подготовка", "Пилот", "Внедрение", "Оценка"]
    descriptions = [
        "роли и критерии",
        "обратная связь",
        "обучение команды",
        "затраты и KPI",
    ]
    frames = []
    for active in range(4):
        image, draw = frame_base(
            "План внедрения",
            "Четыре этапа · три квартала · общий срок не более одного года",
        )
        base_x, y, w, gap = 70, 280, 250, 60
        for i, (label, desc) in enumerate(zip(labels, descriptions)):
            x = base_x + i * (w + gap)
            col = THEME["copper"] if i == active else THEME["grid"]
            draw.rounded_rectangle(
                (x, y, x + w, y + 165),
                radius=18,
                fill=THEME["panel"],
                outline=col,
                width=4 if i == active else 2,
            )
            draw.text(
                (x + 20, y + 20), f"Этап {i + 1}", font=get_font(16), fill=THEME["mint"]
            )
            draw.text((x + 20, y + 58), label, font=get_font(22), fill=THEME["text"])
            draw.text((x + 20, y + 105), desc, font=get_font(17), fill=THEME["muted"])
            if i < 3:
                draw.line(
                    (x + w + 8, y + 82, x + w + gap - 8, y + 82),
                    fill=THEME["mint"],
                    width=3,
                )
                draw.polygon(
                    [
                        (x + w + gap - 8, y + 82),
                        (x + w + gap - 18, y + 76),
                        (x + w + gap - 18, y + 88),
                    ],
                    fill=THEME["mint"],
                )
        for i, quarter in enumerate(("I квартал", "II квартал", "III квартал")):
            x = 185 + i * 420
            draw.rounded_rectangle(
                (x, 515, x + 270, 565),
                radius=14,
                fill=THEME["panel2"],
                outline=THEME["grid"],
                width=1,
            )
            draw_text_center(
                draw, (x + 135, 526), quarter, get_font(17), THEME["copper"]
            )
        draw.text(
            (70, 630),
            "Порядок этапов фиксирован; календарные границы и переходные критерии задаются планом проекта.",
            font=get_font(16),
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    save_gif(frames, ANIMATIONS / "implementation-roadmap-quarters.gif", 650)


def update_readme() -> None:
    path = ROOT / "presentation/README.md"
    text = path.read_text()
    if "## Дополнительные анимации и иконки" in text:
        return
    text += """

## Дополнительные анимации и иконки

### GIF для графиков и объяснения процесса

- `animations/synthetic-dataset-build-and-split.gif` — объём 400k и четыре фактических разбиения; скорость сборки не моделируется.
- `animations/model-family-validation-comparison.gif` — все семейства моделей по общей validation Q MAE.
- `animations/test-results-across-stages.gif` — фактические R12 AUC, адаптация AUC и Q MAE для пяти этапов теста.
- `animations/factor-importance-by-stage.gif` — модельный вклад квалификации, навыков и опыта; в кадре есть оговорка об интерпретации SHAP.
- `animations/human-resources-lifecycle.gif` — управленческий цикл от кадровой потребности до оценки годового результата.
- `animations/risk-control-loop.gif` — пример цепочки «риск → мера → контроль», без выдуманных баллов вероятности.
- `animations/cost-effectiveness-logic.gif` — структура простой сценарной оценки затрат и эффекта, без вымышленных сумм.
- `animations/implementation-roadmap-quarters.gif` — четыре этапа внедрения в пределах трёх кварталов.

Для презентации на светлой подложке рядом с основными GIF автоматически создаются файлы с суффиксом `-light`.

### Иконки по темам диссертации

В `photos/` лежат 14 отдельных файлов `section-icon-*.svg` и `.png` для стратегии УЧР, организации, рынка труда, найма, данных, моделей, оценки, факторов, рисков, права и персональных данных, финансов, внедрения, KPI и диссертации в целом. Для краткого просмотра есть `section-icons-overview.png`. Для заставок разделов соответствующие короткие GIF лежат в `animations/section-icon-*.gif`.

Иконки сделаны по мотивам принципов брендбука ГУАП: фирменный градиент синего `#005AAA` к фиолетовому `#AB3A8D`, при необходимости красный акцент `#E4003A`, одинаковая толщина линий, скруглённые окончания и небольшие разрывы штриха. Это отдельные тематические символы, а не варианты логотипа ГУАП. В брендбуке предписано вести градиент от синего слева/снизу к фиолетовому справа/сверху.

Источники: [официальная страница фирменного стиля ГУАП](https://guap.ru/brand) и [руководство по фирменному стилю, разделы «Цвет» и «Иконки»](https://docs.guap.ru/styles/guap-brand-guide.pdf).

Пересобрать эти дополнительные GIF и иконки:

```bash
MPLCONFIGDIR=.local/matplotlib .venv/bin/python presentation_scripts/build_extended_presentation_assets.py
```
"""
    path.write_text(text)


def main() -> None:
    PHOTOS.mkdir(parents=True, exist_ok=True)
    ANIMATIONS.mkdir(parents=True, exist_ok=True)
    profile, factors, comparison, final_test = load_sources()
    make_icon_collection()
    global LIGHT_VARIANT
    for light in (False, True):
        configure_theme(light=light)
        LIGHT_VARIANT = light
        make_dataset_animation(profile)
        make_family_comparison_animation(comparison)
        make_test_metrics_animation(final_test)
        make_factor_animation(factors)
        make_lifecycle_animation()
        make_risk_controls_animation()
        make_finance_animation()
        make_implementation_animation()
    update_readme()
    print(f"Extended presentation pack written under {ROOT / 'presentation'}")


if __name__ == "__main__":
    main()
