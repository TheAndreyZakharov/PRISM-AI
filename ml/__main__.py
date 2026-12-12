"""Project-local ML commands that have reached their implementation stage."""

import sys


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print("Usage: python -m ml profile --run-id RUN_ID [--source SOURCE_ID]")
        return
    command = sys.argv.pop(1)
    if command != "profile":
        raise SystemExit(f"Unknown command {command!r}.")
    from ml.data_generation.profile_reports import main as profile

    profile()


if __name__ == "__main__":
    main()
