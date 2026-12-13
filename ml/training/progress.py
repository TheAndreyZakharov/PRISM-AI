"""Local training dashboard and durable run summaries."""

import json
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import NamedTuple
from zoneinfo import ZoneInfo

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ml.artifact_io import atomic_json
from ml.training.events import PREFIX

ZONE = ZoneInfo("Europe/Moscow")
STAGES = {
    "match": "Матчинг",
    "screening": "Скрининг",
    "assessment": "Тест",
    "interview": "Интервью",
    "offer": "Оффер",
}
PHASES = {
    "Optuna": "Optuna",
    "Refit": "Повторные обучения",
    "Epoch": "Эпоха",
    "Saving": "Сохранение",
}


class Step(NamedTuple):
    name: str
    command: tuple[str | Path, ...]
    artifact: str
    mode: str = "pipeline"
    family: str = ""
    stage: str = ""
    rows: int = 0

    def complete(self, run: Path) -> bool:
        output = run / self.artifact
        return (
            output.exists()
            if self.mode == "pipeline"
            else (output / "manifest.json").is_file()
        )


def now() -> datetime:
    return datetime.now(ZONE)


def duration(seconds: float) -> str:
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def print_status(run: Path) -> None:
    path = run / "progress.json"
    if not path.is_file():
        raise ValueError(f"Запуск {run.name} ещё не начался.")
    state = json.loads(path.read_text())
    console = Console()
    console.print(
        Text(
            f"{run.name} · {state['percent_complete']}% · {state['completed']}/{state['total']}"
        )
    )
    table = Table(
        "Состояние", "Модель / задача", "Время", header_style="bright_cyan", box=None
    )
    labels = {
        "complete": ("Готово", "green"),
        "running": ("В работе", "yellow"),
        "interrupted": ("Прервано", "yellow"),
        "failed": ("Ошибка", "red"),
        "pending": ("В очереди", "dim"),
    }
    for task in state["tasks"]:
        label, style = labels[task["status"]]
        seconds = task["seconds"]
        table.add_row(
            Text(label, style=style),
            Text(task["name"]),
            "—" if seconds is None else duration(seconds),
        )
    console.print(table)


class Progress:
    def __init__(
        self,
        run: Path,
        steps: tuple[Step, ...],
        plain: bool = False,
        *,
        console: Console | None = None,
    ):
        self.run = run
        self.steps = steps
        self.console = console or Console()
        self.interactive = (
            self.console.is_terminal and not self.console.is_dumb_terminal and not plain
        )
        self.path = run / "progress.json"
        previous = json.loads(self.path.read_text()) if self.path.exists() else {}
        inputs = json.loads((run / "inputs.json").read_text())
        self.dataset = inputs.get("dataset_version", "synthetic-v1")
        self.started_at = previous.get("started_at") or now().isoformat()
        self.prior_seconds = previous.get("active_seconds", 0.0)
        self.seconds = previous.get("task_seconds", {})
        self.resume_clock = time.monotonic()
        self.done = {step.artifact for step in steps if step.complete(run)}
        self.current: Step | None = None
        self.step_clock = self.resume_clock
        self.current_seconds = 0.0
        self.event: dict = {}
        self.samples: list[float] = []
        self.sample_clock = self.resume_clock
        self.recent: deque[str] = deque(maxlen=4)
        self.last_snapshot = self.last_plain = float("-inf")
        self.live = (
            Live(
                console=self.console,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            )
            if self.interactive
            else None
        )

    def elapsed(self) -> float:
        return self.prior_seconds + time.monotonic() - self.resume_clock

    def start(self, step: Step) -> None:
        self.current = step
        self.step_clock = time.monotonic()
        self.current_seconds = self.seconds.get(step.artifact, 0.0)
        self.event = {}
        self.samples = []
        self.recent.clear()
        self.refresh(force=True)

    def accept(self, line: str) -> None:
        if line.startswith(PREFIX):
            try:
                event = json.loads(line[len(PREFIX) :])
            except ValueError:
                event = None
            if isinstance(event, dict) and event.get("phase") in PHASES:
                if event["phase"] != self.event.get("phase"):
                    rows = {
                        key: self.event[key]
                        for key in ("train_rows", "validation_rows")
                        if key in self.event
                    }
                    self.samples = []
                    self.event = rows
                seconds = event.get("seconds")
                if isinstance(seconds, (float, int)) and seconds > 0:
                    self.samples.append(seconds)
                    self.sample_clock = time.monotonic()
                self.event.update(event)
                return
        if trimmed := line.strip():
            self.recent.append(trimmed)
            if not self.interactive:
                self.console.print(Text(trimmed), highlight=False)

    def finish(self) -> None:
        if self.current:
            self.seconds[self.current.artifact] = (
                self.current_seconds + time.monotonic() - self.step_clock
            )
            self.done.add(self.current.artifact)
            self.current = None
        self.refresh(force=True)

    def estimate(self) -> tuple[float | None, float | None, float | None]:
        rates = defaultdict(list)
        for step in self.steps:
            seconds = self.seconds.get(step.artifact)
            if step.artifact in self.done and seconds:
                for key in (step.family, step.mode):
                    rates[key].append(seconds / max(1, step.rows))
        remaining = defaultdict(float)
        unknown = set()
        for step in self.steps:
            if step.artifact in self.done:
                continue
            candidates = rates[step.family] or rates[step.mode]
            if not candidates:
                unknown.add(step.mode)
                continue
            budget = median(candidates) * max(1, step.rows)
            if step == self.current:
                budget = max(
                    0.0,
                    budget
                    - self.current_seconds
                    - (time.monotonic() - self.step_clock),
                )
            remaining[step.mode] += budget
        current = None
        if len(self.samples) >= 2 and self.event["phase"] in {
            "Optuna",
            "Refit",
            "Epoch",
        }:
            left = self.event["total"] - self.event["done"]
            if self.event["phase"] == "Epoch":
                left = min(left, max(0, self.event["patience"] - self.event["stalled"]))
            current = max(
                0.0,
                median(self.samples[-8:]) * left
                - (time.monotonic() - self.sample_clock),
            )
        active_mode = self.current.mode if self.current else None
        series = (
            remaining[active_mode]
            if active_mode and active_mode not in unknown
            else None
        )
        return (None if unknown else sum(remaining.values())), current, series

    def snapshot(self, status: str) -> dict:
        timestamp = now()
        remaining, current_eta, same_mode_eta = self.estimate()
        active = self.current.artifact if self.current else None
        seconds = dict(self.seconds)
        if active:
            seconds[active] = self.current_seconds + time.monotonic() - self.step_clock
        return {
            "run_id": self.run.name,
            "dataset": self.dataset,
            "status": status,
            "started_at": self.started_at,
            "updated_at": timestamp.isoformat(),
            "active_seconds": round(self.elapsed(), 2),
            "wall_seconds": round(
                (timestamp - datetime.fromisoformat(self.started_at)).total_seconds(), 2
            ),
            "completed": len(self.done),
            "total": len(self.steps),
            "percent_complete": round(100 * len(self.done) / len(self.steps), 2),
            "eta_seconds": None if remaining is None else round(remaining, 2),
            "estimated_finish": None
            if remaining is None
            else (timestamp + timedelta(seconds=remaining)).isoformat(),
            "current_phase_eta_seconds": current_eta,
            "current_group_eta_seconds": same_mode_eta,
            "current": {"artifact": active, **self.event} if active else None,
            "task_seconds": seconds,
            "tasks": [
                {
                    "name": step.name,
                    "family": step.family or None,
                    "stage": step.stage or None,
                    "artifact": step.artifact,
                    "status": "complete"
                    if step.artifact in self.done
                    else status
                    if step.artifact == active
                    else "pending",
                    "seconds": seconds.get(step.artifact),
                }
                for step in self.steps
            ],
        }

    def render(self, state: dict) -> Group:
        percent = state["percent_complete"]
        elapsed = duration(state["active_seconds"])
        start = datetime.fromisoformat(self.started_at).strftime("%d.%m %H:%M:%S")
        eta_line = "Окончание оценивается по мере завершения прогонов"
        if state["status"] == "completed":
            eta_line = "Обучение и отчёт готовы"
        elif state["status"] in {"failed", "interrupted"}:
            eta_line = "Запуск остановлен · повтор команды продолжит очередь"
        elif state["estimated_finish"]:
            finish = datetime.fromisoformat(state["estimated_finish"]).strftime(
                "%d.%m %H:%M МСК"
            )
            eta_line = (
                f"Осталось ≈ {duration(state['eta_seconds'])}   Окончание ≈ {finish}"
            )
        elif (
            (group_eta := state["current_group_eta_seconds"]) is not None
            and self.current
            and self.current.mode != "pipeline"
        ):
            label = (
                "Классические модели"
                if self.current.mode == "classical"
                else "Нейросети"
            )
            eta_line = (
                f"{label} ≈ {duration(group_eta)}   Для всей очереди набираются замеры"
            )
        width = min(30, max(10, self.console.width // 3))
        fill = int(percent * width / 100)
        headline = Text.assemble(
            ("━" * fill, "bright_cyan"),
            ("─" * (width - fill), "dim"),
            f"  {percent:.1f}%  Задачи {state['completed']}/{state['total']}\n",
            f"Старт {start} МСК   В работе {elapsed}   С начала {duration(state['wall_seconds'])}\n",
            (eta_line, "yellow"),
        )
        activity = Text(self.current.name if self.current else "Очередь", style="bold")
        if self.current and self.current.rows:
            activity.append(
                f"  ·  train {self.event.get('train_rows', self.current.rows):,}"
            )
        if self.current and self.event.get("validation_rows") is not None:
            activity.append(f"  ·  val {self.event['validation_rows']:,}")
        if self.event and self.current:
            stage = PHASES[self.event["phase"]]
            activity.append(f"\n{stage} {self.event['done']}/{self.event['total']}")
            for key, label in (
                ("train_loss", "train loss"),
                ("validation_loss", "val loss"),
                ("value", self.event.get("metric", "метрика")),
                ("best", "лучшее"),
                ("best_epoch", "лучшая эпоха"),
                ("seconds", "последняя, с"),
                ("seed", "seed"),
            ):
                if self.event.get(key) is not None:
                    value = self.event[key]
                    activity.append(
                        f"  ·  {label} {value:.5g}"
                        if isinstance(value, float)
                        else f"  ·  {label} {value}"
                    )
            if state["current_phase_eta_seconds"] is not None:
                label = (
                    "До возможной ранней остановки"
                    if self.event["phase"] == "Epoch"
                    else "Остаток текущей серии"
                )
                activity.append(
                    f"\n{label} ≈ {duration(state['current_phase_eta_seconds'])}",
                    style="yellow",
                )
        table = Table(title="Готово по стадиям", header_style="bright_cyan", box=None)
        table.add_column("Модель")
        for name in STAGES.values():
            table.add_column(name, justify="right")
        table.add_column("Всего", justify="right")
        groups = defaultdict(list)
        for step in self.steps:
            if step.family:
                groups[step.family].append(step)

        def cell(jobs):
            if not jobs:
                return Text("—", style="dim")
            finished = sum(job.artifact in self.done for job in jobs)
            style = (
                "green"
                if finished == len(jobs)
                else "yellow"
                if self.current in jobs
                else "dim"
            )
            return Text(f"{finished}/{len(jobs)}", style=style)

        for family, jobs in groups.items():
            table.add_row(
                family,
                *(
                    cell([job for job in jobs if job.stage == stage])
                    for stage in STAGES
                ),
                cell(jobs),
            )
        auxiliary = {
            "Базовые": ("baselines", "observed-baselines"),
            "Стоимость и срок": ("vacancy",),
            "Удержание": ("survival",),
            "Текст": ("matching-documents", "matching-evidence.json"),
            "Диагностика и отчёт": ("temporal.json", "stage-comparison", "report"),
        }
        extra_line = Text()
        for label, artifacts in auxiliary.items():
            extra_line.append(f"{label} ")
            extra_line.append_text(
                cell([step for step in self.steps if step.artifact in artifacts])
            )
            extra_line.append("   ")
        tail = [
            Text(line, style="dim", overflow="ellipsis", no_wrap=True)
            for line in list(self.recent)[-2:]
            if self.console.height >= 27
        ]
        return Group(
            Panel(
                headline,
                title=f"PRISM-AI · D3 · {self.dataset} · {self.run.name}",
            ),
            activity,
            table,
            extra_line,
            *tail,
        )

    def refresh(self, *, force: bool = False, status: str = "running") -> dict:
        clock = time.monotonic()
        state = self.snapshot(status)
        if force or clock - self.last_snapshot >= 10:
            atomic_json(self.path, state)
            self.last_snapshot = clock
        if self.live:
            self.live.update(self.render(state), refresh=True)
        elif force or clock - self.last_plain >= 60:
            task = f" · {self.current.name}" if self.current else ""
            series = (
                f" · {self.event['phase']} {self.event['done']}/{self.event['total']}"
                if self.current and self.event
                else ""
            )
            eta = (
                f" · осталось ≈ {duration(state['eta_seconds'])}"
                if state["eta_seconds"] is not None and status == "running"
                else ""
            )
            self.console.print(
                Text(
                    f"{state['completed']}/{state['total']} · {state['percent_complete']:.1f}% · {duration(state['active_seconds'])}{task}{series}{eta}"
                )
            )
            self.last_plain = clock
        return state

    def write_summary(
        self,
        state: dict,
        inputs: dict,
        protocol: dict,
        architecture: dict,
        search: dict,
    ) -> Path:
        for step, item in zip(self.steps, state["tasks"], strict=True):
            output = self.run / step.artifact
            candidate = output if output.is_file() else output / "manifest.json"
            if candidate.is_file():
                result = json.loads(candidate.read_text())
                if step.mode == "neural":
                    item["model"] = {
                        key: result[key]
                        for key in (
                            "family",
                            "stage",
                            "label_origin",
                            "targets",
                            "seed",
                            "device",
                            "training_rows",
                            "validation_rows",
                            "best_epoch",
                            "best_validation_loss",
                            "validation_metrics",
                        )
                    }
                    item["model"]["epochs"] = len(result["records"])
                elif step.mode == "classical":
                    item["model"] = {
                        key: result[key]
                        for key in (
                            "task",
                            "train_rows",
                            "validation_rows",
                            "best_parameters",
                            "best_objective",
                            "refits",
                        )
                    }
                    item["model"]["trials"] = len(result["trials"])
                item["result_file"] = str(candidate.relative_to(self.run))
            elif (output / "metrics.json").is_file():
                item["result_file"] = f"{step.artifact}/metrics.json"
        path = self.run / "summary.json"
        atomic_json(
            path,
            {
                **state,
                "finished_at": state["updated_at"],
                "inputs": inputs,
                "protocol": protocol,
                "architecture": architecture,
                "classical_search": search,
                "report": "report/index.md",
                "log": "training.log",
            },
        )
        summary = self.run / "summary.md"
        lines = [
            f"# PRISM-AI · D3 · {self.dataset} · {self.run.name}",
            "",
            f"- Начало — {state['started_at']}",
            f"- Завершение — {state['updated_at']}",
            f"- Время работы — {duration(state['active_seconds'])}",
            f"- Время от старта — {duration(state['wall_seconds'])}",
            f"- Задачи — {state['completed']}/{state['total']}",
            "",
            "[Подробные параметры и метрики](summary.json) · [Отчёт о сравнении](report/index.md) · [Полный журнал](training.log)",
            "",
            "| Задача | Длительность | Результат |",
            "| --- | ---: | --- |",
        ]
        for item in state["tasks"]:
            spent = "—" if item["seconds"] is None else duration(item["seconds"])
            result_file = item.get("result_file")
            result = f"[Метрики]({result_file})" if result_file else "Готово"
            lines.append(f"| {item['name']} | {spent} | {result} |")
        partial = summary.with_suffix(".partial")
        partial.write_text("\n".join(lines) + "\n", encoding="utf-8")
        partial.replace(summary)
        return summary
