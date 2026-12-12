"""Project-local ML commands that have reached their implementation stage."""

import sys


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print(
            "Usage: python -m ml profile --run-id RUN_ID [--source SOURCE_ID]\n"
            "       python -m ml engineering-corpus [--check] [--output PATH]\n"
            "       python -m ml generator-evidence [--check] [--output PATH]\n"
            "       python -m ml build-dataset [--profile acceptance|release] [--check] [--output PATH]"
        )
        return
    command = sys.argv.pop(1)
    match command:
        case "profile":
            from ml.data_generation.profile_reports import main as profile

            profile()
        case "engineering-corpus":
            from ml.data_generation.engineering_corpus import main as engineering_corpus

            engineering_corpus()
        case "generator-evidence":
            from ml.data_generation.generator_evidence import main as generator_evidence

            generator_evidence()
        case "build-dataset":
            from ml.data_generation.build_dataset import main as build_dataset

            build_dataset()
        case _:
            raise SystemExit(f"Unknown command {command!r}.")


if __name__ == "__main__":
    main()
