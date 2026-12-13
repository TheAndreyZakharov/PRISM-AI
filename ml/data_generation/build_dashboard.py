"""Run a synthetic dataset build with a persistent terminal progress dashboard."""

import argparse
import json
import os
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from ml.artifact_io import atomic_json
from ml.data_generation.build_dataset import OUTPUTS
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import digest

ZONE = ZoneInfo("Europe/Moscow")
PREFIX = "PRISM_BUILD_EVENT="
PHASES = {
    "population": "Создание популяции",
    "preparing_split": "Подготовка части",
    "generating_applications": "Генерация заявок",
    "validating_split": "Проверка и запись части",
    "split_complete": "Часть готова",
    "building_audit": "Сбор аудита",
    "complete": "Выпуск опубликован",
}


def time_label(seconds: float | None) -> str:
    if seconds is None:
        return "считаю по скорости"
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours} ч {minutes:02} мин"
    return f"{minutes} мин {seconds:02} с"


class BuildDashboard:
    def __init__(self, run: Path, dataset: str, destination: Path, plain: bool):
        self.run = run
        self.dataset = dataset
        self.destination = destination
        self.console = Console()
        self.interactive = self.console.is_terminal and not plain
        self.started = time.monotonic()
        self.started_at = datetime.now(ZONE).isoformat(timespec="seconds")
        self.event = {
            "phase": "starting",
            "applications_generated": 0,
            "applications_validated": 0,
            "applications_total": 0,
            "split_total": 0,
        }
        self.lines: deque[str] = deque(maxlen=5)
        self.samples: deque[tuple[float, int]] = deque(maxlen=8)
        self.last_draw = 0.0
        self.status = "running"
        self.live = (
            Live(
                self.render(),
                console=self.console,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            )
            if self.interactive
            else None
        )

    def accept(self, line: str) -> None:
        if line.startswith(PREFIX):
            try:
                event = json.loads(line[len(PREFIX) :])
            except ValueError:
                event = None
            if isinstance(event, dict):
                self.event.update(event)
                self.samples.append(
                    (time.monotonic(), int(self.event.get("applications_generated", 0)))
                )
                self.save()
                self.refresh()
                return
        message = line.rstrip()
        if message:
            self.lines.append(message)
            if not self.interactive:
                self.console.print(Text(message, highlight=False))

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def eta(self) -> float | None:
        if len(self.samples) < 2:
            return None
        first_time, first_rows = self.samples[0]
        last_time, last_rows = self.samples[-1]
        rate = (last_rows - first_rows) / max(0.1, last_time - first_time)
        remaining = int(self.event.get("applications_total", 0)) - int(
            self.event.get("applications_generated", 0)
        )
        if rate <= 0 or remaining <= 0:
            return None
        # Add a 12% allowance for split validation, parquet writes and publication.
        return remaining / rate * 1.12

    def render(self):
        event = self.event
        total = int(event.get("applications_total", 0))
        generated = min(total, int(event.get("applications_generated", 0)))
        validated = min(total, int(event.get("applications_validated", 0)))
        # Application generation is most of the run; split checks and publication
        # account for the remaining progress after generated row counts catch up.
        percent = (
            100.0
            if event.get("phase") == "complete"
            else min(99.0, 90 * generated / total + 9 * validated / total)
            if total
            else 0.0
        )
        head = Table.grid(expand=True)
        head.add_column(ratio=1)
        head.add_column(justify="right")
        head.add_row(
            Text(f"PRISM-AI · сбор {self.dataset}", style="bold bright_cyan"),
            Text(f"{percent:5.1f}%", style="bold green"),
        )
        phase = PHASES.get(str(event.get("phase")), "Запуск")
        split = event.get("split") or "—"
        index, count = event.get("split_index"), int(event.get("split_total", 0))
        split_label = f"{index}/{count} · {split}" if index else split
        head.add_row(
            Text(f"Этап: {phase} · часть: {split_label}"),
            Text(self.time_status()),
        )
        head.add_row(
            Text(f"Заявки созданы: {generated:,} / {total:,}"),
            Text(f"Проверены: {validated:,} / {total:,}"),
        )
        bar = ProgressBar(total=1000, completed=int(percent * 10), width=None)
        details = Table.grid(expand=True)
        details.add_column()
        details.add_row(bar)
        details.add_row(
            Text(
                f"Начало: {self.started_at} · сохранение: {self.destination.relative_to(ROOT)}"
            )
        )
        recent = "\n".join(self.lines) if self.lines else "Подготовка процесса…"
        return Group(
            Panel(Group(head, details), border_style="bright_blue"),
            Panel(
                Text(recent, overflow="fold"), title="Ход сборки", border_style="dim"
            ),
        )

    def save(self) -> None:
        elapsed = self.elapsed()
        total = int(self.event.get("applications_total", 0))
        generated = min(total, int(self.event.get("applications_generated", 0)))
        validated = min(total, int(self.event.get("applications_validated", 0)))
        progress = {
            "dataset": self.dataset,
            "destination": str(self.destination),
            "started_at": self.started_at,
            "elapsed_seconds": round(elapsed, 1),
            "eta_seconds": None if self.eta() is None else round(self.eta(), 1),
            "estimated_finish": (
                None
                if self.eta() is None
                else (datetime.now(ZONE) + timedelta(seconds=self.eta())).isoformat(
                    timespec="seconds"
                )
            ),
            "phase": self.event.get("phase"),
            "split": self.event.get("split"),
            "split_index": self.event.get("split_index"),
            "split_total": self.event.get("split_total"),
            "applications_generated": generated,
            "applications_validated": validated,
            "applications_total": total,
            "status": self.status,
        }
        if total:
            progress["percent_complete"] = round(
                100
                if self.event.get("phase") == "complete"
                else min(99, 90 * generated / total + 9 * validated / total),
                1,
            )
        atomic_json(self.run / "progress.json", progress)

    def time_status(self) -> str:
        eta = self.eta()
        finish = (
            "—"
            if eta is None
            else (datetime.now(ZONE) + timedelta(seconds=eta)).strftime("%H:%M:%S")
        )
        return (
            f"прошло {time_label(self.elapsed())} · осталось ~{time_label(eta)}"
            f" · окончание около {finish}"
        )

    def refresh(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last_draw < 0.8:
            return
        self.last_draw = now
        if self.live:
            self.live.update(self.render(), refresh=True)

    def finish(self, status: str, return_code: int) -> None:
        self.status = status
        self.event["return_code"] = return_code
        self.event["finished_at"] = datetime.now(ZONE).isoformat(timespec="seconds")
        self.save()
        if status == "completed":
            manifest_path = self.destination / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            atomic_json(
                self.run / "summary.json",
                {
                    "dataset": self.dataset,
                    "dataset_version": manifest["dataset_version"],
                    "destination": str(self.destination),
                    "manifest_sha256": digest(manifest_path),
                    "applications": {
                        name: tables["applications"]["rows"]
                        for name, tables in manifest["files"].items()
                        if name != "audit"
                    },
                    "started_at": self.started_at,
                    "finished_at": self.event["finished_at"],
                    "elapsed_seconds": round(self.elapsed(), 1),
                    "status": status,
                },
            )
        if self.live:
            self.refresh(force=True)
        else:
            self.console.print(self.render())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("synthetic-v2",), default="synthetic-v2")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--plain", action="store_true")
    args = parser.parse_args()
    destination = (args.output or ROOT / OUTPUTS[args.dataset]).resolve()
    if not destination.is_relative_to(ROOT / "data" / "synthetic"):
        raise SystemExit(
            "Dataset releases must be kept under data/synthetic in this repository."
        )
    if destination.exists():
        raise SystemExit(f"Refusing to overwrite existing dataset: {destination}")
    stamp = datetime.now(ZONE).strftime("%Y%m%d-%H%M%S")
    run = ROOT / ".local" / "dataset-builds" / f"{args.dataset}-{stamp}"
    run.mkdir(parents=True, exist_ok=False)
    dashboard = BuildDashboard(run, args.dataset, destination, args.plain)
    command = [
        sys.executable,
        "-m",
        "ml",
        "build",
        "--profile",
        args.dataset,
        "--output",
        str(destination),
    ]
    environment = os.environ | {"PRISM_BUILD_EVENTS": "1", "PYTHONUNBUFFERED": "1"}
    status, code = "failed", 1
    with (run / "build.log").open("a", encoding="utf-8") as log:
        log.write("$ " + " ".join(command) + "\n")
        log.flush()
        if dashboard.live:
            dashboard.live.start()
        try:
            with subprocess.Popen(
                command,
                cwd=ROOT,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            ) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    dashboard.accept(line.rstrip("\n"))
                code = process.wait()
            status = "completed" if code == 0 else "failed"
        except KeyboardInterrupt:
            status, code = "interrupted", 130
            raise
        finally:
            dashboard.finish(status, code)
            if dashboard.live:
                dashboard.live.stop()
    if code:
        raise SystemExit(code)
    print(f"Dataset release: {destination.relative_to(ROOT)}")
    print(f"Build log: {(run / 'build.log').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
