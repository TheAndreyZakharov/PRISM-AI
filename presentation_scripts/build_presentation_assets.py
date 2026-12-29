#!/usr/bin/env python3
"""Build a compact, source-linked visual pack for the PRISM-AI presentation."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "presentation" / "photos"
ANIMATIONS = ROOT / "presentation" / "animations"
DARK_THEME = {
    "bg": "#111416",
    "panel": "#1B2023",
    "panel2": "#232A2D",
    "text": "#F2EFEA",
    "muted": "#A8B0AF",
    "copper": "#D59A62",
    "copper2": "#A86E42",
    "mint": "#75B9A6",
    "blue": "#7897B7",
    "grid": "#343B3E",
}
LIGHT_THEME = {
    "bg": "#FFFFFF",
    "panel": "#F5F7FA",
    "panel2": "#EDF1F5",
    "text": "#17232F",
    "muted": "#526171",
    "copper": "#A96531",
    "copper2": "#8D542A",
    "mint": "#2F806F",
    "blue": "#547A9C",
    "grid": "#D5DDE5",
}
THEME = dict(DARK_THEME)
LIGHT_MODE = False
STAGES = ["match", "screening", "assessment", "interview", "offer"]
STAGE_RU = ["Подбор", "Скрининг", "Оценка", "Интервью", "Оффер"]
SELECTED_SEEDS = {
    "match": "20261030",
    "screening": "20261101",
    "assessment": "20261031",
    "interview": "20261102",
    "offer": "20261031",
}
ROLE_RU = {
    "equipment_selection": "Подбор оборудования",
    "installation": "Монтаж",
    "service_commissioning": "Сервис и пусконаладка",
    "system_design": "Проектирование систем",
    "technical_procurement": "Технические закупки",
    "technical_sales": "Технические продажи",
}


def setup(*, light: bool = False) -> None:
    global LIGHT_MODE
    THEME.clear()
    THEME.update(LIGHT_THEME if light else DARK_THEME)
    LIGHT_MODE = light
    PHOTOS.mkdir(parents=True, exist_ok=True)
    ANIMATIONS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "figure.facecolor": THEME["bg"],
            "axes.facecolor": THEME["panel"],
            "savefig.facecolor": THEME["bg"],
            "text.color": THEME["text"],
            "axes.labelcolor": THEME["muted"],
            "xtick.color": THEME["muted"],
            "ytick.color": THEME["muted"],
            "font.family": "DejaVu Sans",
            "font.size": 12,
            "axes.titleweight": "bold",
            "axes.edgecolor": THEME["grid"],
            "svg.fonttype": "none",
        }
    )


def style_axis(ax, *, grid_axis: str = "x") -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(THEME["grid"])
    ax.spines["bottom"].set_color(THEME["grid"])
    ax.grid(axis=grid_axis, color=THEME["grid"], linewidth=0.8, alpha=0.7)
    ax.set_axisbelow(True)


def save_figure(fig, name: str) -> None:
    suffix = "-light" if LIGHT_MODE else ""
    fig.savefig(PHOTOS / f"{name}{suffix}.png", dpi=160, bbox_inches="tight")
    svg_path = PHOTOS / f"{name}{suffix}.svg"
    fig.savefig(svg_path, bbox_inches="tight")
    svg_path.write_text(
        "\n".join(line.rstrip() for line in svg_path.read_text().splitlines()) + "\n"
    )
    plt.close(fig)


def load_sources() -> tuple[dict, dict, dict[str, float], dict[str, dict]]:
    profile = json.loads(
        (ROOT / "reports/synthetic/v2/analysis/profile.json").read_text()
    )
    factors = json.loads(
        (
            ROOT / "reports/synthetic/v2/models/factor-analysis/factor-analysis.json"
        ).read_text()
    )
    comparison_path = ROOT / "reports/models/training/synthetic-v2-full/comparison.csv"
    by_family: dict[str, list[float]] = {}
    with comparison_path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if (
                row["target"] == "Q"
                and row["label_origin"] == "potential"
                and row["metric"] == "mae"
            ):
                by_family.setdefault(row["family"], []).append(float(row["value"]))

    evaluation = (ROOT / "reports/synthetic/v2/models/evaluation.md").read_text()
    table: dict[str, dict] = {}
    in_metrics = False
    for line in evaluation.splitlines():
        if line.startswith("| Stage | n | P MAE"):
            in_metrics = True
            continue
        if in_metrics and line.startswith("| ---"):
            continue
        if in_metrics and line.startswith("|"):
            cells = [part.strip() for part in line.strip("|").split("|")]
            if len(cells) == 9 and cells[0] in STAGES:
                table[cells[0]] = {
                    "n": int(cells[1].replace(",", "")),
                    "q_mae": float(cells[4]),
                    "r12_auc": float(cells[6]),
                    "a_auc": float(cells[8]),
                }
        elif in_metrics and not line.startswith("|"):
            break
    if set(table) != set(STAGES):
        raise ValueError(
            "Could not parse all five final test stages from evaluation.md"
        )
    return (
        profile,
        factors,
        {family: sum(values) / len(values) for family, values in by_family.items()},
        table,
    )


def make_cover() -> None:
    fig, ax = plt.subplots(figsize=(16, 9))
    ax.set_facecolor(THEME["bg"])
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 9)
    ax.axis("off")
    # Abstract technical-workflow motif, not a documentary photograph.
    for x, y, r in [(11.5, 6.3, 1.25), (13.1, 4.6, 0.82), (10.8, 3.0, 0.65)]:
        circle = plt.Circle(
            (x, y), r, fill=False, linewidth=2.2, color=THEME["copper"], alpha=0.8
        )
        ax.add_patch(circle)
        ax.plot(
            [x - r * 0.55, x + r * 0.55],
            [y, y],
            color=THEME["copper"],
            lw=1.2,
            alpha=0.55,
        )
        ax.plot(
            [x, x],
            [y - r * 0.55, y + r * 0.55],
            color=THEME["copper"],
            lw=1.2,
            alpha=0.55,
        )
    for a, b in [
        ((10.4, 5.4), (11.8, 4.9)),
        ((12.3, 5.3), (12.8, 5.0)),
        ((11.2, 3.6), (12.7, 4.1)),
    ]:
        ax.plot([a[0], b[0]], [a[1], b[1]], color=THEME["mint"], lw=2, alpha=0.8)
        ax.scatter([a[0], b[0]], [a[1], b[1]], s=38, color=THEME["mint"], zorder=4)
    ax.text(0.9, 7.4, "PRISM-AI", fontsize=22, color=THEME["copper"], weight="bold")
    ax.text(
        0.9,
        5.8,
        "Исследование подходов\nк подбору персонала",
        fontsize=32,
        weight="bold",
        linespacing=1.22,
    )
    ax.text(
        0.95,
        4.2,
        "и разработка стратегии обеспечения\nчеловеческими ресурсами предприятия",
        fontsize=20,
        color=THEME["muted"],
        linespacing=1.38,
    )
    ax.plot([0.95, 6.8], [3.45, 3.45], color=THEME["copper"], lw=2.5)
    ax.text(
        0.95,
        2.75,
        "Учебный проект для инженерно-сантехнического профиля",
        fontsize=15,
        color=THEME["muted"],
    )
    ax.text(
        0.95,
        0.75,
        "Графитовая схема · синтетические данные · решение принимает специалист",
        fontsize=11,
        color=THEME["muted"],
    )
    save_figure(fig, "cover-visual")


def make_workflow() -> None:
    fig, ax = plt.subplots(figsize=(16, 8.8))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 9)
    ax.axis("off")
    ax.text(
        0.4,
        8.35,
        "Как PRISM-AI поддерживает решение о найме",
        fontsize=25,
        weight="bold",
    )
    ax.text(
        0.45,
        7.8,
        "Два источника данных → прогнозы → проверка человеком",
        fontsize=14,
        color=THEME["muted"],
    )
    boxes = [
        (0.5, 5.25, 2.8, 1.65, "Вакансия", "роль · навыки · опыт"),
        (0.5, 3.15, 2.8, 1.65, "Кандидат", "резюме · факты этапов"),
        (
            4.45,
            4.15,
            3.0,
            2.0,
            "Локальная модель",
            "этапный прогноз\nобъяснимые факторы",
        ),
        (8.45, 4.15, 2.75, 2.0, "Рекрутер", "сравнение\nоценка специалистом"),
        (12.15, 4.15, 3.25, 2.0, "Решение", "выбор и следующий шаг"),
    ]
    for x, y, w, h, title, body in boxes:
        box = FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.08,rounding_size=0.16",
            facecolor=THEME["panel"],
            edgecolor=THEME["copper"]
            if title in {"Локальная модель", "Рекрутер"}
            else THEME["grid"],
            linewidth=1.5,
        )
        ax.add_patch(box)
        ax.text(x + 0.22, y + 1.35, title, fontsize=14, weight="bold")
        ax.text(
            x + 0.22,
            y + 0.55,
            body,
            fontsize=10.5,
            color=THEME["muted"],
            linespacing=1.4,
        )
    for start, end in [
        ((3.3, 6.05), (4.4, 5.35)),
        ((3.3, 3.95), (4.4, 4.95)),
        ((7.45, 5.15), (8.4, 5.15)),
        ((11.2, 5.15), (12.1, 5.15)),
    ]:
        ax.add_patch(
            FancyArrowPatch(
                start,
                end,
                arrowstyle="-|>",
                mutation_scale=15,
                linewidth=1.7,
                color=THEME["mint"],
            )
        )
    ax.add_patch(
        FancyBboxPatch(
            (4.45, 1.65),
            6.75,
            1.2,
            boxstyle="round,pad=0.08,rounding_size=0.16",
            facecolor=THEME["panel2"],
            edgecolor=THEME["grid"],
            linewidth=1.0,
        )
    )
    ax.text(
        4.78,
        2.33,
        "История этапов · заметки · сравнение кандидатов · обратная связь",
        fontsize=12.5,
    )
    ax.add_patch(
        FancyArrowPatch(
            (9.75, 4.1),
            (9.75, 2.9),
            arrowstyle="-|>",
            mutation_scale=15,
            linewidth=1.4,
            color=THEME["copper"],
        )
    )
    ax.text(
        0.55,
        1.15,
        "Прогноз помогает структурировать оценку. Он не принимает решение и не заменяет собеседование.",
        fontsize=13,
        color=THEME["copper"],
    )
    save_figure(fig, "project-workflow")


def make_dataset(profile: dict) -> None:
    counts = profile["partition_counts"]
    order = [
        ("train", "Обучение", THEME["copper"]),
        ("validation_select", "Выбор", THEME["mint"]),
        ("validation_calibration", "Калибровка", THEME["blue"]),
        ("test", "Итоговый тест", "#B87978"),
    ]
    vals = [counts[key]["applications"] for key, _, _ in order]
    fig, (ax, role_ax) = plt.subplots(
        1, 2, figsize=(16, 8), gridspec_kw={"width_ratios": [1.15, 1]}
    )
    fig.suptitle(
        "Синтетический датасет synthetic-v2",
        fontsize=24,
        weight="bold",
        x=0.08,
        ha="left",
        y=0.97,
    )
    ax.set_title(
        "400 000 заявок: разбиение без смешивания", loc="left", pad=20, fontsize=15
    )
    left = 0
    for (key, label, color), value in zip(order, vals):
        ax.barh(
            [0],
            [value],
            left=left,
            height=0.58,
            color=color,
            edgecolor=THEME["bg"],
            linewidth=2,
        )
        left += value
    ax.set_xlim(0, sum(vals))
    ax.set_yticks([])
    ax.set_xticks(
        [0, 100_000, 200_000, 300_000, 400_000], ["0", "100k", "200k", "300k", "400k"]
    )
    style_axis(ax)
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch

    ax.legend(
        handles=[
            Patch(facecolor=color, label=f"{label} · {value // 1000}k")
            for (_, label, color), value in zip(order, vals)
        ],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.40),
        ncol=2,
        frameon=False,
        fontsize=10,
        labelcolor=THEME["text"],
    )
    role_data = profile["train_potential_outcomes_by_role"]
    roles = sorted(role_data, key=lambda key: role_data[key]["applications"])
    short_roles = {
        "equipment_selection": "Оборудование",
        "installation": "Монтаж",
        "service_commissioning": "Сервис",
        "system_design": "Проектирование",
        "technical_procurement": "Закупки",
        "technical_sales": "Продажи",
    }
    role_ax.barh(
        [short_roles[r] for r in roles],
        [role_data[r]["applications"] for r in roles],
        color=THEME["copper"],
        height=0.62,
    )
    role_ax.set_title(
        "Инженерные и рабочие сценарии\n(состав обучающей части)",
        loc="left",
        pad=20,
        fontsize=15,
    )
    role_ax.set_xlabel("Заявки")
    role_ax.xaxis.set_major_formatter(
        matplotlib.ticker.FuncFormatter(lambda x, _: f"{int(x / 1000)}k")
    )
    style_axis(role_ax)
    role_ax.tick_params(axis="y", labelsize=9, pad=8)
    fig.text(
        0.08,
        0.03,
        "Все записи синтетические; тестовая часть отделена от обучения и настройки.",
        color=THEME["muted"],
        fontsize=11,
    )
    fig.tight_layout(rect=(0.04, 0.07, 0.98, 0.92))
    save_figure(fig, "synthetic-dataset-design")


def make_family_comparison(by_family: dict[str, float]) -> None:
    names = {
        "ft_transformer": "FT-Transformer",
        "mlp": "MLP",
        "lightgbm": "LightGBM",
        "multitask_ft_transformer": "MTL FT-Transformer",
        "xgboost": "XGBoost",
        "random_forest": "Random Forest",
        "catboost": "CatBoost",
        "linear": "Linear baseline",
        "dummy": "Dummy baseline",
    }
    items = sorted(by_family.items(), key=lambda x: x[1])
    fig, ax = plt.subplots(figsize=(15.5, 8.5))
    bars = ax.barh(
        [names.get(k, k) for k, _ in items][::-1],
        [v for _, v in items][::-1],
        color=[
            THEME["copper"]
            if k == "ft_transformer"
            else THEME["mint"]
            if k
            in {
                "mlp",
                "lightgbm",
                "multitask_ft_transformer",
                "xgboost",
                "random_forest",
                "catboost",
            }
            else THEME["blue"]
            for k, _ in items
        ][::-1],
        height=0.65,
    )
    ax.set_xlim(0.06, 0.18)
    ax.set_xlabel("Средняя Q MAE · ниже лучше")
    ax.set_title(
        "Сравнение семейств моделей на выборочной валидации",
        loc="left",
        pad=18,
        fontsize=23,
        weight="bold",
    )
    style_axis(ax)
    for bar, (_, value) in zip(bars, items[::-1]):
        ax.text(
            value + 0.002,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.3f}",
            va="center",
            fontsize=11,
            color=THEME["text"],
        )
    fig.text(
        0.1,
        0.035,
        "Среднее по 5 этапам и доступным seed-результатам; отбор модели выполнялся до открытия тестовой выборки.",
        fontsize=10.5,
        color=THEME["muted"],
    )
    fig.tight_layout(rect=(0.06, 0.08, 0.98, 0.94))
    save_figure(fig, "model-family-validation")


def make_final_test(test: dict[str, dict]) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(17, 7.8))
    fig.suptitle(
        "Финальная проверка замороженной модели · тестовая выборка",
        x=0.06,
        ha="left",
        y=0.98,
        fontsize=22,
        weight="bold",
    )
    x = list(range(5))
    for ax, key, title, color, ylim in [
        (
            axes[0],
            "r12_auc",
            "Удержание 12 мес.\nROC-AUC",
            THEME["copper"],
            (0.72, 0.89),
        ),
        (
            axes[1],
            "a_auc",
            "Успешность адаптации\nROC-AUC",
            THEME["mint"],
            (0.76, 0.88),
        ),
        (
            axes[2],
            "q_mae",
            "Качество работы\nMAE · ниже лучше",
            THEME["blue"],
            (0.07, 0.095),
        ),
    ]:
        vals = [test[s][key] for s in STAGES]
        ax.plot(x, vals, marker="o", markersize=8, linewidth=3, color=color)
        ax.fill_between(x, vals, [ylim[0]] * 5, color=color, alpha=0.12)
        ax.set_xticks(x, STAGE_RU, rotation=24, ha="right")
        ax.set_ylim(*ylim)
        ax.set_title(title, loc="left", fontsize=14, pad=16)
        style_axis(ax, grid_axis="y")
        for i, v in enumerate(vals):
            ax.annotate(
                f"{v:.3f}" if key != "q_mae" else f"{v:.4f}",
                (i, v),
                xytext=(0, 10),
                textcoords="offset points",
                ha="center",
                fontsize=10,
                color=THEME["text"],
            )
        ax.grid(axis="x", visible=False)
    fig.text(
        0.06,
        0.025,
        "synthetic-v2 · тест не использовался для выбора архитектуры или порогов. Это не оценка точности на реальных сотрудниках.",
        fontsize=10.5,
        color=THEME["muted"],
    )
    fig.tight_layout(rect=(0.04, 0.07, 0.98, 0.9))
    save_figure(fig, "final-test-metrics-by-stage")


def make_training_curves() -> None:
    fig, axes = plt.subplots(2, 3, figsize=(16, 8.5))
    fig.suptitle(
        "Кривые обучения выбранной модели по этапам",
        x=0.055,
        ha="left",
        y=0.99,
        fontsize=23,
        weight="bold",
    )
    for ax, stage in zip(axes.flat, STAGES):
        seed = SELECTED_SEEDS[stage]
        path = (
            ROOT
            / f"reports/models/training/synthetic-v2-full/neural/potential-{stage}-multitask_ft_transformer-Q-{seed}/metrics.json"
        )
        metrics = json.loads(path.read_text())
        rows = metrics["records"]
        epochs = [row["epoch"] for row in rows]
        train = [row["train_loss"] for row in rows]
        valid = [row["validation_loss"] for row in rows]
        best = int(metrics["best_epoch"])
        ax.plot(epochs, train, color=THEME["mint"], lw=2, label="Train")
        ax.plot(epochs, valid, color=THEME["copper"], lw=2, label="Validation")
        ax.axvline(best, color=THEME["muted"], linestyle="--", lw=1, alpha=0.75)
        ax.scatter(
            [best],
            [valid[best - 1]],
            color=THEME["copper"],
            edgecolor=THEME["text"],
            linewidth=0.7,
            s=48,
            zorder=4,
        )
        ax.set_title(
            f"{STAGE_RU[STAGES.index(stage)]} · лучшая эпоха {best}",
            loc="left",
            fontsize=12,
            pad=8,
        )
        ax.set_xlabel("Эпоха", fontsize=9)
        ax.set_ylabel("Loss", fontsize=9)
        style_axis(ax, grid_axis="y")
        ax.tick_params(labelsize=8)
        if stage == "match":
            ax.legend(frameon=False, fontsize=8, labelcolor=THEME["text"])
    axes.flat[-1].axis("off")
    fig.text(
        0.06,
        0.025,
        "Выбранные модели MTL FT-Transformer · фактические кривые loss · пунктир показывает лучшую эпоху на валидации.",
        fontsize=10,
        color=THEME["muted"],
    )
    fig.tight_layout(rect=(0.04, 0.07, 0.98, 0.92))
    save_figure(fig, "training-curves-by-stage")


def make_factor_signals(factors: dict) -> None:
    shap = factors["frozen_model_stage_shap"]
    fig, (ax, role_ax) = plt.subplots(
        1, 2, figsize=(16.5, 9), gridspec_kw={"width_ratios": [1.05, 1]}
    )
    fig.suptitle(
        "Что связано с прогнозом качества",
        x=0.06,
        ha="left",
        y=0.98,
        fontsize=24,
        weight="bold",
    )
    features = ["qualification_score", "skill_score", "experience_score"]
    labels = ["Квалификация", "Навыки", "Опыт"]
    width = 0.22
    for j, (feature, label, color) in enumerate(
        zip(features, labels, [THEME["copper"], THEME["mint"], THEME["blue"]])
    ):
        vals = [shap[s][feature]["mean_abs_shap_q"] for s in STAGES]
        offsets = [i + (j - 1) * width for i in range(5)]
        ax.bar(offsets, vals, width=width, color=color, label=label)
    ax.set_xticks(range(5), STAGE_RU, rotation=22, ha="right")
    ax.set_ylabel("Средний |SHAP| для Q")
    ax.set_title("Вклад в прогноз модели по этапам", loc="left", fontsize=14)
    style_axis(ax, grid_axis="y")
    ax.legend(frameon=False, ncol=1, labelcolor=THEME["text"])
    roles = list(factors["match_train_associations_by_role"])
    assoc = factors["match_train_associations_by_role"]
    matrix = [
        [
            assoc[r]["features"][f]["spearman_rho"]
            for f in ["match_score", "skill_score", "experience_score"]
        ]
        for r in roles
    ]
    role_ax.imshow(matrix, cmap="viridis", vmin=0.35, vmax=0.76, aspect="auto")
    role_ax.set_xticks([0, 1, 2], ["Подбор", "Навыки", "Опыт"])
    role_ax.set_yticks(range(len(roles)), [ROLE_RU[r] for r in roles])
    role_ax.set_title(
        "Связь признака с Q\n(Спирмен ρ, обучающая синтетика)", loc="left", fontsize=14
    )
    for i, row in enumerate(matrix):
        for j, value in enumerate(row):
            role_ax.text(
                j,
                i,
                f"{value:.2f}",
                ha="center",
                va="center",
                color="white",
                fontsize=10,
                weight="bold",
            )
    role_ax.tick_params(axis="y", labelsize=9)
    fig.text(
        0.06,
        0.052,
        "В генераторе: навыки 0,55 · опыт 0,30 · квалификация 0,15.",
        fontsize=10.5,
        color=THEME["copper"],
    )
    fig.text(
        0.06,
        0.025,
        "Модельный вклад и однофакторная корреляция отвечают на разные вопросы; это синтетические связи, не причинные эффекты.",
        fontsize=10.5,
        color=THEME["muted"],
    )
    fig.tight_layout(rect=(0.04, 0.10, 0.98, 0.91))
    save_figure(fig, "factor-signals-and-role-patterns")


def make_roadmap() -> None:
    fig, ax = plt.subplots(figsize=(16, 8))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 8)
    ax.axis("off")
    ax.text(
        0.45, 7.2, "Предлагаемое внедрение: до одного года", fontsize=25, weight="bold"
    )
    ax.text(
        0.5,
        6.55,
        "Четыре управляемых этапа · три квартала · контроль эффекта после запуска",
        fontsize=14,
        color=THEME["muted"],
    )
    cards = [
        (0.55, "1", "Подготовка", "роли · критерии\nответственные"),
        (4.4, "2", "Пилотирование", "ограниченный контур\nобратная связь"),
        (8.25, "3", "Внедрение", "обучение команды\nрабочий процесс"),
        (12.1, "4", "Оценка", "затраты · риски\nпоказатели результата"),
    ]
    for i, (x, number, title, details) in enumerate(cards):
        color = THEME["copper"] if i in (0, 3) else THEME["mint"]
        ax.add_patch(
            FancyBboxPatch(
                (x, 3.35),
                3.2,
                2.35,
                boxstyle="round,pad=0.1,rounding_size=0.2",
                facecolor=THEME["panel"],
                edgecolor=color,
                linewidth=1.6,
            )
        )
        ax.text(x + 0.22, 5.04, number, fontsize=27, color=color, weight="bold")
        ax.text(x + 0.88, 4.9, title, fontsize=15, weight="bold")
        ax.text(
            x + 0.25, 4.05, details, fontsize=12, color=THEME["muted"], linespacing=1.45
        )
        if i < 3:
            ax.add_patch(
                FancyArrowPatch(
                    (x + 3.22, 4.52),
                    (x + 3.78, 4.52),
                    arrowstyle="-|>",
                    mutation_scale=16,
                    color=THEME["copper"],
                    linewidth=1.8,
                )
            )
    for x, label in [(2.4, "I квартал"), (7.6, "II квартал"), (12.55, "III квартал")]:
        ax.text(
            x,
            2.55,
            label,
            fontsize=12,
            color=THEME["copper"],
            weight="bold",
            ha="center",
        )
    ax.plot([0.8, 15.2], [2.9, 2.9], color=THEME["grid"], lw=1.2)
    ax.text(
        0.55,
        1.15,
        "Экономическая часть: структура затрат и ориентировочная оценка эффективности без чрезмерно детализированной модели.",
        fontsize=12,
        color=THEME["muted"],
    )
    save_figure(fig, "implementation-roadmap")


def get_font(size: int) -> ImageFont.FreeTypeFont:
    font_path = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
    return ImageFont.truetype(str(font_path), size)


def make_learning_gif() -> None:
    seed = "20261030"
    metrics_path = (
        ROOT
        / f"reports/models/training/synthetic-v2-full/neural/potential-match-multitask_ft_transformer-Q-{seed}/metrics.json"
    )
    data = json.loads(metrics_path.read_text())
    records = data["records"]
    best_epoch = int(data["best_epoch"])
    epochs = [r["epoch"] for r in records]
    train = [r["train_loss"] for r in records]
    valid = [r["validation_loss"] for r in records]
    frames: list[Image.Image] = []
    for end in range(1, len(records) + 1):
        fig, ax = plt.subplots(figsize=(10, 5.8))
        ax.plot(
            epochs[:end],
            train[:end],
            color=THEME["mint"],
            lw=2.8,
            marker="o",
            ms=3.5,
            label="Train loss",
        )
        ax.plot(
            epochs[:end],
            valid[:end],
            color=THEME["copper"],
            lw=2.8,
            marker="o",
            ms=3.5,
            label="Validation loss",
        )
        ax.axvline(best_epoch, color=THEME["muted"], linestyle="--", lw=1.2, alpha=0.8)
        if end >= best_epoch:
            ax.scatter(
                [best_epoch],
                [valid[best_epoch - 1]],
                s=95,
                color=THEME["copper"],
                edgecolor=THEME["text"],
                linewidth=1.2,
                zorder=5,
            )
            ax.annotate(
                f"best epoch {best_epoch}",
                (best_epoch, valid[best_epoch - 1]),
                xytext=(8, 14),
                textcoords="offset points",
                color=THEME["text"],
                fontsize=10,
            )
        ax.set_title(
            f"Как обучалась модель · эпоха {epochs[end - 1]} / {epochs[-1]}",
            loc="left",
            fontsize=18,
            weight="bold",
            pad=14,
        )
        ax.set_xlabel("Эпоха")
        ax.set_ylabel("Loss")
        ax.set_xlim(1, max(epochs))
        lo = min(min(train), min(valid)) - 0.001
        hi = max(max(train), max(valid)) + 0.001
        ax.set_ylim(lo, hi)
        style_axis(ax, grid_axis="y")
        ax.legend(frameon=False, labelcolor=THEME["text"])
        fig.text(
            0.1,
            0.02,
            "Фактическая кривая: MTL FT-Transformer · этап подбора · Q · seed 20261030",
            fontsize=9.5,
            color=THEME["muted"],
        )
        fig.tight_layout(rect=(0.05, 0.07, 0.98, 0.92))
        stream = io.BytesIO()
        fig.savefig(stream, format="png", dpi=90, facecolor=THEME["bg"])
        plt.close(fig)
        stream.seek(0)
        frames.append(Image.open(stream).convert("RGB").copy())
    # A short hold on the selected epoch makes the model-selection point visible in a slide.
    frames.extend([frames[-1]] * 5)
    suffix = "-light" if LIGHT_MODE else ""
    frames[0].save(
        ANIMATIONS / f"match-model-learning{suffix}.gif",
        save_all=True,
        append_images=frames[1:],
        duration=180,
        loop=0,
        optimize=True,
    )


def make_workflow_gif() -> None:
    width, height = 1440, 810
    font_title, font_label, font_small = get_font(42), get_font(22), get_font(17)
    stages = ["Данные", "Прогноз модели", "Оценка рекрутера", "Решение и план"]
    descriptions = [
        "вакансия +\nкандидат",
        "вероятности\nи факторы",
        "сравнение и\nобсуждение",
        "следующий шаг\nпроцесса",
    ]
    frames: list[Image.Image] = []
    for active in range(len(stages)):
        image = Image.new("RGB", (width, height), THEME["bg"])
        draw = ImageDraw.Draw(image)
        draw.text(
            (70, 58), "Поддержка решения о найме", font=font_title, fill=THEME["text"]
        )
        draw.text(
            (73, 120),
            "Анимация последовательности процесса · окончательное решение остаётся у человека",
            font=font_small,
            fill=THEME["muted"],
        )
        x0, gap, box_w, box_h, y0 = 60, 56, 300, 190, 300
        for i, (label, desc) in enumerate(zip(stages, descriptions)):
            x = x0 + i * (box_w + gap)
            color = THEME["copper"] if i == active else THEME["grid"]
            fill = THEME["panel2"] if i == active else THEME["panel"]
            draw.rounded_rectangle(
                (x, y0, x + box_w, y0 + box_h),
                radius=22,
                fill=fill,
                outline=color,
                width=4 if i == active else 2,
            )
            draw.text(
                (x + 20, y0 + 34),
                f"0{i + 1}",
                font=font_small,
                fill=THEME["mint"] if i <= active else THEME["muted"],
            )
            draw.text((x + 20, y0 + 72), label, font=font_label, fill=THEME["text"])
            draw.multiline_text(
                (x + 20, y0 + 124),
                desc,
                font=font_small,
                fill=THEME["muted"],
                spacing=4,
            )
            if i < len(stages) - 1:
                draw.line(
                    (
                        x + box_w + 3,
                        y0 + box_h // 2,
                        x + box_w + gap - 3,
                        y0 + box_h // 2,
                    ),
                    fill=THEME["mint"],
                    width=4,
                )
                draw.polygon(
                    [
                        (x + box_w + gap - 3, y0 + box_h // 2),
                        (x + box_w + gap - 13, y0 + box_h // 2 - 7),
                        (x + box_w + gap - 13, y0 + box_h // 2 + 7),
                    ],
                    fill=THEME["mint"],
                )
        draw.rounded_rectangle(
            (225, 565, 1215, 660),
            radius=18,
            fill=THEME["panel"],
            outline=THEME["grid"],
            width=2,
        )
        draw.text(
            (265, 596),
            "История этапов   ·   заметки   ·   сопоставление   ·   обратная связь",
            font=font_label,
            fill=THEME["muted"],
        )
        frames.append(image)
    frames.extend([frames[-1]] * 4)
    suffix = "-light" if LIGHT_MODE else ""
    frames[0].save(
        ANIMATIONS / f"recruitment-workflow{suffix}.gif",
        save_all=True,
        append_images=frames[1:],
        duration=650,
        loop=0,
        optimize=True,
    )


def copy_logo() -> None:
    source = ROOT / "apps/desktop/assets/prism-ai-icon.png"
    Image.open(source).convert("RGBA").save(PHOTOS / "prism-ai-logo.png")


def main() -> None:
    profile, factors, comparison, final_test = load_sources()
    for light in (False, True):
        setup(light=light)
        make_cover()
        make_workflow()
        make_dataset(profile)
        make_family_comparison(comparison)
        make_final_test(final_test)
        make_training_curves()
        make_factor_signals(factors)
        make_roadmap()
        make_learning_gif()
        make_workflow_gif()
    copy_logo()
    print(f"Dark and light presentation assets written to {PHOTOS} and {ANIMATIONS}")


if __name__ == "__main__":
    main()
