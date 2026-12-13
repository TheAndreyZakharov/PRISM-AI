"""Project-local ML commands that have reached their implementation stage."""

import sys


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print(
            "Usage: python -m ml profile --run-id RUN_ID [--source SOURCE_ID]\n"
            "       python -m ml engineering-corpus [--check] [--output PATH]\n"
            "       python -m ml generator-evidence [--check] [--output PATH]\n"
            "       python -m ml build [--profile acceptance|release|synthetic-v2] [--output PATH]\n"
            "       python -m ml validate [--profile acceptance|release] [--output PATH]\n"
            "       python -m ml train --run-id ID --preprocessors PATH [--resume] [--stop-after COUNT]\n"
            "       python -m ml train classical --help\n"
            "       python -m ml train neural --help\n"
            "       python -m ml evaluate --run-id ID [--partial]\n"
            "       python -m ml calibrate [--version VERSION]\n"
            "       python -m ml export [--version VERSION]\n"
            "       python -m ml evaluate-final [--version VERSION]\n"
            "       python -m ml replay-model BUNDLE\n"
            "       python -m ml register-model VERSION [--activate]"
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
        case "build" | "build-dataset" | "validate":
            from ml.data_generation.build_dataset import main as build_dataset

            if command == "validate":
                sys.argv.insert(1, "--check")
            build_dataset()
        case "train":
            mode = sys.argv[1] if len(sys.argv) > 1 else None
            sys.argv[0] = "python -m ml train"
            match mode:
                case "classical":
                    from ml.modeling.classical import main as train

                    sys.argv[0] += " " + sys.argv.pop(1)
                case "neural":
                    from ml.modeling.neural_fitting import main as train

                    sys.argv[0] += " " + sys.argv.pop(1)
                case _:
                    from ml.training.benchmark import main as train

            train()
        case "evaluate":
            from ml.modeling.development_report import main as evaluate

            sys.argv[0] = "python -m ml evaluate"
            evaluate()
        case "calibrate":
            from ml.modeling.calibrate_release import main as calibrate

            calibrate()
        case "export":
            from ml.modeling.export_release import main as export

            export()
        case "evaluate-final":
            from ml.modeling.evaluate_release import main as evaluate_final

            evaluate_final()
        case "replay-model":
            from ml.inference.replay import main as replay_model

            replay_model()
        case "register-model":
            from ml.modeling.register_release import main as register_model

            register_model()
        case _:
            raise SystemExit(f"Unknown command {command!r}.")


if __name__ == "__main__":
    main()
