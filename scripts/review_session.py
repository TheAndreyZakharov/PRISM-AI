"""Time paired reviews and collect blind grades on synthetic material only."""

import argparse
import json
import statistics
import time
from pathlib import Path
from random import SystemRandom
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
CARDS = ROOT / "reports/product/paired-review/cards.json"
HOME = ROOT / ".local/paired-review"


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def order(cards, person):
    return [
        (c, c["number"] % 2 == (person == "B"))
        for c in (cards if person == "A" else reversed(cards))
    ]


def show(card):
    print(card["role"], card["resume"], sep="\n")
    for j, r in enumerate(card["requirements"], 1):
        print(j, "*" if r["mandatory"] else " ", r["text"])


def collect(cards, person):
    print(
        "Разберите требования (* обязательные), назовите факты или пробелы, обоснуйте следующий шаг. Не указывайте участника и режим в ответе."
    )
    for card, assisted in order(cards, person):
        path = HOME / f"{person}-{card['number']:02d}.json"
        if path.exists():
            continue
        print("С прогнозом PRISM-AI" if assisted else "Вручную")
        input("Enter — открыть следующую заявку и запустить таймер ")
        start = time.monotonic()
        show(card)
        if assisted:
            print(
                "Сохранённый прогноз Q", card["forecast"], "Решение остаётся за вами."
            )
        answer = input("Запишите оценку, обоснование и следующий шаг в одной строке\n")
        elapsed = time.monotonic() - start
        interruption = input("Опишите прерывания или нажмите Enter, если их не было ")
        save(
            path,
            dict(
                id=uuid4().hex,
                number=card["number"],
                assisted=assisted,
                answer=answer,
                seconds=elapsed,
                interruption=interruption,
            ),
        )


def grades(cards):
    files = [
        HOME / f"{p}-{card['number']:02d}.json" for p in ("A", "B") for card in cards
    ]
    if any(not f.exists() for f in files):
        raise SystemExit("Сначала нужны ответы обоих участников на все заявки.")
    rows = [read(f) for f in files]
    SystemRandom().shuffle(rows)
    for row in rows:
        path = HOME / f"grade-{row['id']}.json"
        card = cards[row["number"] - 1]
        if not path.exists():
            show(card)
            print("Ответ участника", row["answer"])
            n = len(card["requirements"])
            while True:
                mask = input(
                    f"Введите {n} цифр по порядку требований (1 — рассмотрено, 0 — пропуск) "
                ).strip()
                if len(mask) == n and set(mask) <= {"0", "1"}:
                    break
            justified = input(
                "Факт или пробел, критерий и следующее действие обоснованы? 1 — да, 0 — нет "
            )
            if justified not in ("0", "1"):
                raise SystemExit("Оценка не сохранена. Повторите команду.")
            save(path, {"mask": mask, "justified": int(justified)})
        row.update(read(path))
    return rows


def summary(rows, cards):
    by_number = {c["number"]: c for c in cards}
    output = {}
    times = {}
    for assisted in (False, True):
        group = [row for row in rows if row["assisted"] == assisted]
        times[assisted] = {row["number"]: row["seconds"] for row in group}
        if set(times[assisted]) != set(by_number) or len(group) != len(cards):
            raise ValueError("Нужны полные пары без дубликатов")
        flags = [
            (req["mandatory"], value == "1")
            for row in group
            for req, value in zip(
                by_number[row["number"]]["requirements"], row["mask"], strict=True
            )
        ]
        output["prism" if assisted else "manual"] = {
            "mean_seconds": statistics.mean(times[assisted].values()),
            "missed_required": sum(needed and not done for needed, done in flags),
            "completeness": sum(done for _, done in flags) / len(flags),
            "justified_share": statistics.mean(row["justified"] for row in group),
            "interruptions": sum(bool(row["interruption"].strip()) for row in group),
        }
    paired = [times[False][i] - times[True][i] for i in by_number]
    output.update(
        mean_seconds_saved=statistics.mean(paired),
        median_seconds_saved=statistics.median(paired),
        paired_seconds_saved=paired,
    )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["A", "B", "grade"])
    args = parser.parse_args()
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    cards = read(CARDS)
    if args.step == "grade":
        path = HOME / "summary.json"
        if not path.exists():
            save(path, summary(grades(cards), cards))
        print(path, json.dumps(read(path), indent=2))
    else:
        collect(cards, args.step)


if __name__ == "__main__":
    main()
