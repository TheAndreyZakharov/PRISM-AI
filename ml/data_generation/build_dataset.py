"""Build the reproducible PRISM-AI conditional recruitment dataset."""

import argparse
import json
import os
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

from ml.data_generation.analytical_contract import METRICS, check_contract
from ml.data_generation.analytical_schema import (
    from_records,
    load_schema,
    validate_release,
    validate_table,
)
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import REPORT, digest, encode, write_json
from ml.data_generation.source_catalog import load_source_catalog
from ml.data_generation.synthetic_outcomes import outcomes
from ml.data_generation.synthetic_people import (
    candidates,
    generation_window,
    linked_id,
    vacancies,
)
from ml.data_generation.synthetic_population import (
    CONFIG,
    RECEIPT,
    V2_CONFIG,
    SyntheticSplit,
    freeze_population,
    load_generator,
    seeded,
    verify_population,
)
from ml.data_generation.synthetic_process import (
    application_progress,
    expense_row,
    schedule_offers,
)
from ml.data_generation.synthetic_text import VARIANT_COUNT, resume_text
from ml.data_generation.synthetic_validation import audit_fairness, audit_partition
from ml.evaluation.definitions import Fact, quality_definitions

OUTPUTS = {
    "acceptance": ".local/c3/acceptance-v1",
    "release": "data/synthetic/v1",
    "synthetic-v2": "data/synthetic/v2",
}
CONFIGS = {"acceptance": CONFIG, "release": CONFIG, "synthetic-v2": V2_CONFIG}


def fairness_rows(config, population):
    rng = seeded(config, population.profile, "fairness-pairs")
    for index, pair_id in enumerate(population.fairness_pair_ids):
        role = config.active_profiles[index % len(config.active_profiles)]
        base = resume_text(
            role,
            rng.randrange(VARIANT_COUNT),
            [f"Практическая задача — {role.tasks[0].lower()}"],
            max(12, role.experience_months[0]),
            True,
        )
        # Audit-only attribute, absent from ordinary documents, features and labels.
        signature = sha256(base.encode("utf-8")).hexdigest()
        for variant, age in enumerate(("34", "54")):
            yield {
                "pair_id": pair_id,
                "variant": variant,
                "scenario_key": role.id,
                "professional_signature": "sha256:" + signature,
                "changed_attribute": "age",
                "changed_value": age,
                "controlled_text": f"{base}\nВозраст — {age} лет.",
            }


def _vacancy_status(config, vacancy, apps, cutoff, rng):
    if vacancy.intake_end > cutoff or any(app.pending for app in apps):
        return
    last_confirmed = max(event["available_at"] for app in apps for event in app.events)
    closed = max(vacancy.intake_end, last_confirmed)
    filled = sum(app.start is not None for app in apps) == vacancy.row["headcount"]
    vacancy.row.update(
        closed_at=closed,
        close_available_at=closed,
        close_status="filled" if filled else "unfilled",
    )
    if rng.random() >= config.settings["economics.costs"]["coverage_gap_share"]:
        vacancy.row.update(
            costs_complete_through=closed, costs_coverage_available_at=closed
        )


def _posting_cost(config, vacancy, partition, rng):
    settings = config.settings["economics.costs"]
    midpoint = sum(vacancy.member.profile.gross_monthly_rub) * 50
    amount = round(
        rng.uniform(*settings["posting_cost_rub"])
        * vacancy.midpoint_minor
        / midpoint
        * 100
    )
    moment = Fact(vacancy.row["opened_at"], vacancy.row["available_at"])
    return expense_row(
        linked_id(vacancy.member.identity, "posting-cost"),
        vacancy.member.identity,
        partition,
        "posting",
        moment,
        amount,
    )


def generate_partition(config, schema, pop, split, start_quantiles, progress=None):
    _, cutoff = generation_window(config)
    profile = pop.profile
    people = candidates(
        config,
        split.candidates,
        split.name,
        seeded(config, profile, split.name + ":people"),
    )
    openings = vacancies(
        config,
        split.vacancies,
        split.name,
        seeded(config, profile, split.name + ":vacancies"),
    )
    apps, queues = application_progress(
        config, schema, split, people, openings, cutoff, profile, progress=progress
    )
    by_vacancy = defaultdict(list)
    for app in apps.values():
        by_vacancy[app.vacancy.member.identity].append(app)
    out = {table: [] for table in schema["tables"]}
    for person in people.values():
        out["candidates"].append(person.row)
        out["documents"].append(person.document)
    for vid, vacancy in openings.items():
        schedule_offers(config, schema, vacancy, queues[vid], start_quantiles)
        rng = seeded(config, profile, vid + ":costs")
        _vacancy_status(config, vacancy, by_vacancy[vid], cutoff, rng)
        out["vacancies"].append(vacancy.row)
        out["documents"].append(vacancy.document)
        out["vacancy_requirements"].extend(vacancy.requirements)
        out["vacancy_cost_events"].append(
            _posting_cost(config, vacancy, split.name, rng)
        )
    for aid, app in apps.items():
        out["applications"].append(app.row)
        out["match_snapshots"].append(app.match)
        out["application_events"].extend(app.events)
        out["vacancy_cost_events"].extend(app.expenses)
        if app.offer is not None:
            out["offers"].append(app.offer)
        labels, observed = outcomes(
            aid,
            split.name,
            app.vacancy.member.profile.family,
            app.candidate.scenario,
            app.fit,
            app.start,
            app.accepted_id,
            cutoff,
            config.settings,
            seeded(config, profile, aid + ":employment"),
            quality_config=quality_definitions(config.quality_path),
        )
        out["training_labels"].append(labels)
        out["employment_outcomes"].append(observed)
    support = Counter(
        (
            person.member.profile.family,
            person.member.profile.level,
            person.experience_basis,
            person.experience_support,
        )
        for person in people.values()
    )
    sources = {
        "experience": [
            {
                "family": family,
                "level": level,
                "backoff": basis,
                "sample_n": n,
                "candidates": count,
            }
            for (family, level, basis, n), count in sorted(support.items())
        ]
    }
    return out, sources


def _write_table(table, path: Path, root: Path) -> dict:
    pq.write_table(table, path, compression="snappy", row_group_size=32768)
    return {
        "path": path.relative_to(root).as_posix(),
        "rows": table.num_rows,
        "sha256": digest(path),
    }


def _source_metadata():
    return [
        {
            "source_id": source.id,
            "url": str(source.url),
            "version": (
                f"git:{source.version}"
                if source.acquisition.get("method") == "pinned_github_file"
                else source.version
            ),
            "date_obtained": source.checked_on.isoformat(),
            "license_or_terms": source.terms,
        }
        for source in load_source_catalog().sources
        if source.id
        in {
            "resume-screening-200k",
            "hrmd-recruitment",
            "engineering-market-b5",
            "esco-en",
        }
    ]


def _code_commit() -> str:
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    return f"git:{revision}"


def _generator_fingerprints(config):
    paths = [
        Path(__file__),
        config.config_path,
        config.quality_path,
        METRICS,
        *(
            Path(__file__).with_name(file + ".py")
            for file in (
                "synthetic_people",
                "synthetic_population",
                "synthetic_outcomes",
                "synthetic_text",
                "synthetic_process",
                "synthetic_validation",
                "analytical_schema",
                "analytical_contract",
            )
        ),
        *(
            ROOT / "ml/evaluation" / (file + ".py")
            for file in ("matching", "quality", "definitions")
        ),
    ]
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in paths}


def _membership_digest(config, profile: str, quota: dict) -> str:
    if config.version == "synthetic-v1" and profile == "release":
        if quota != json.loads(RECEIPT.read_text(encoding="utf-8")):
            raise ValueError(
                "Release assignments differ from the frozen population manifest."
            )
        return digest(RECEIPT)
    return "sha256:" + sha256(encode(quota).encode("utf-8")).hexdigest()


def build(config, profile: str, destination: Path, progress=None) -> dict:
    """Write a new release atomically and retain incomplete runs for diagnosis."""
    destination = destination.resolve()
    expected_version = {"release": "synthetic-v1", "synthetic-v2": "synthetic-v2"}.get(
        profile
    )
    if expected_version and config.version != expected_version:
        raise ValueError(
            f"Profile {profile} requires {expected_version} generator inputs."
        )
    if destination.exists():
        raise FileExistsError(f"A release already exists at {destination}.")
    contract = check_contract(config.quality_path)
    schema = load_schema()
    population = freeze_population(config, profile)
    quota = verify_population(config, population)
    membership_digest = _membership_digest(config, profile, quota)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(
        tempfile.mkdtemp(prefix=destination.name + ".partial-", dir=destination.parent)
    )
    source = json.loads((REPORT / "measurements.json").read_text(encoding="utf-8"))
    source_key = config.settings["funnel.start_delay"]["source_field"]
    start_quantiles = source["hrmd_hire_to_join"]["stats"][source_key]["quantiles"]
    output_files, checks = {}, {}
    _, cutoff = generation_window(config)
    application_total = sum(
        partition["counts"]["applications"]
        for partition in quota["partitions"].values()
    )
    generated_rows = 0
    validated_rows = 0

    def emit(phase, split=None, split_index=None, split_rows=0):
        if progress is not None:
            progress(
                {
                    "phase": phase,
                    "split": split,
                    "split_index": split_index,
                    "split_total": len(population.splits),
                    "split_rows": split_rows,
                    "applications_generated": generated_rows,
                    "applications_validated": validated_rows,
                    "applications_total": application_total,
                }
            )

    emit("population")
    for split_index, split in enumerate(population.splits, start=1):
        print(
            f"Generating {split.name}: {len(split.assignments):,} applications",
            flush=True,
        )
        emit("preparing_split", split.name, split_index)

        def on_application_progress(done, total):
            nonlocal generated_rows
            generated_rows = validated_rows + done
            emit("generating_applications", split.name, split_index, done)

        rows, support = generate_partition(
            config,
            schema,
            population,
            split,
            start_quantiles,
            progress=on_application_progress,
        )
        emit("validating_split", split.name, split_index, len(split.assignments))
        checks[split.name] = dict(
            audit_partition(rows, cutoff), empirical_support=support
        )
        tables = {
            table: from_records(schema, table, items) for table, items in rows.items()
        }
        validate_release(schema, tables)
        directory = staged / split.name
        directory.mkdir()
        output_files[split.name] = {
            table: _write_table(value, directory / (table + ".parquet"), staged)
            for table, value in tables.items()
            if table != "fairness_pairs"
        }
        print(f"Validated and wrote {split.name}", flush=True)
        validated_rows += len(split.assignments)
        generated_rows = validated_rows
        emit("split_complete", split.name, split_index, len(split.assignments))
        del rows, tables
    emit("building_audit")
    audit = list(fairness_rows(config, population))
    checks["fairness"] = audit_fairness(audit, len(population.fairness_pair_ids))
    output_files["audit"] = {
        "fairness_pairs": _write_table(
            from_records(schema, "fairness_pairs", audit),
            staged / "fairness_pairs.parquet",
            staged,
        )
    }
    manifest = {
        "dataset_version": config.version,
        "population_profile": profile,
        "generator_config": config.config_path.relative_to(ROOT).as_posix(),
        "quality_labels_config": config.quality_path.relative_to(ROOT).as_posix(),
        "data_origin": "synthetic_recruitment_timeline",
        "label_origin": "scenario_dag_and_configured_potential_and_censored_observed_outcomes",
        "sources": _source_metadata(),
        "seed": config.seed,
        "code_commit": _code_commit(),
        "working_tree_generator_sources": _generator_fingerprints(config),
        "toolchain": {"pyarrow": pyarrow.__version__, "parquet_compression": "snappy"},
        "configuration": config.fingerprints,
        "settings": config.settings,
        "operation_as_of": cutoff.isoformat(),
        "contract": contract,
        "population": quota,
        "split_membership_sha256": membership_digest,
        "files": output_files,
        "checks": checks,
        "reproduce_command": (
            "caffeinate -i ./.venv/bin/python -m ml build "
            f"--profile {profile}"
            + (
                f" --generator-config {config.config_path.relative_to(ROOT).as_posix()}"
                if config.config_path != CONFIGS[profile]
                else ""
            )
            + (
                f" --seed {config.seed}"
                if config.seed
                != read_yaml(config.config_path)
                .get("overrides", {})
                .get("population.release", {})
                .get("seed", 20261030)
                else ""
            )
            + (
                (
                    f" --output {destination.relative_to(ROOT).as_posix()}"
                    if destination.is_relative_to(ROOT)
                    else f" --output {destination.as_posix()}"
                )
                if destination != ROOT / OUTPUTS[profile]
                else ""
            )
        ),
    }
    write_json(staged / "manifest.json", manifest)
    if destination.exists():
        raise FileExistsError(
            f"Another build published {destination}. Staged files remain at {staged}."
        )
    staged.rename(destination)
    emit("complete")
    return manifest


def _check_membership(rows: dict, split: SyntheticSplit) -> None:
    if {
        (row["candidate_id"], row["role_family"], row["seniority"])
        for row in rows["candidates"]
    } != {
        (member.identity, member.profile.family, member.profile.level)
        for member in split.candidates
    }:
        raise ValueError(f"Candidate membership differs in {split.name}.")
    if {
        (
            row["vacancy_id"],
            row["role_profile_id"],
            row["role_family"],
            row["seniority"],
        )
        for row in rows["vacancies"]
    } != {
        (
            member.identity,
            member.profile.id,
            member.profile.family,
            member.profile.level,
        )
        for member in split.vacancies
    }:
        raise ValueError(f"Vacancy membership differs in {split.name}.")
    if {
        (row["application_id"], row["candidate_id"], row["vacancy_id"])
        for row in rows["applications"]
    } != {
        (app.identity, app.candidate_id, app.vacancy_id) for app in split.assignments
    }:
        raise ValueError(f"Application membership differs in {split.name}.")


def check(destination: Path) -> dict:
    destination = destination.resolve()
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    schema = load_schema()
    config_path = (
        ROOT / manifest.get("generator_config", "data/config/generator.yml")
    ).resolve()
    config = load_generator(config_path, seed_override=manifest["seed"])
    if "generator_config" in manifest and (
        manifest["dataset_version"] != config.version
        or manifest["quality_labels_config"]
        != config.quality_path.relative_to(ROOT).as_posix()
        or manifest["configuration"] != config.fingerprints
        or manifest["working_tree_generator_sources"] != _generator_fingerprints(config)
    ):
        raise ValueError("The dataset's versioned generator inputs have changed.")
    check_contract(config.quality_path)
    population = freeze_population(config, manifest["population_profile"])
    quota = verify_population(config, population)
    if (
        quota != manifest["population"]
        or _membership_digest(config, population.profile, quota)
        != manifest["split_membership_sha256"]
    ):
        raise ValueError("Population manifest differs from the frozen assignments.")
    frozen_splits = {split.name: split for split in population.splits}
    cutoff = datetime.fromisoformat(manifest["operation_as_of"])
    if cutoff != generation_window(config)[1]:
        raise ValueError("The snapshot date differs from the generator configuration.")
    expected = set(schema["partitions"]) | {"audit"}
    if set(manifest["files"]) != expected:
        raise ValueError("Wrong dataset partitions.")
    for split, files in manifest["files"].items():
        audit_only = split == "audit"
        required = (
            {"fairness_pairs"}
            if audit_only
            else set(schema["tables"]) - {"fairness_pairs"}
        )
        if set(files) != required:
            raise ValueError(f"Missing tables in {split}.")
        tables = {}
        for table, entry in files.items():
            path = (destination / entry["path"]).resolve()
            if not path.is_relative_to(destination) or digest(path) != entry["sha256"]:
                raise ValueError(f"Changed or invalid file {split}/{table}.")
            tables[table] = pq.read_table(path)
            if tables[table].num_rows != entry["rows"]:
                raise ValueError(f"Row count mismatch for {split}/{table}.")
            if not audit_only and set(
                tables[table]["partition"].unique().to_pylist()
            ) - {split}:
                raise ValueError(f"Cross-partition row in {split}/{table}.")
        if audit_only:
            table = tables["fairness_pairs"]
            validate_table(schema, "fairness_pairs", table)
            audit_rows = table.to_pylist()
            if {row["pair_id"] for row in audit_rows} != set(
                population.fairness_pair_ids
            ):
                raise ValueError("Audit membership differs from the frozen pairs.")
            computed = audit_fairness(audit_rows, len(population.fairness_pair_ids))
        else:
            tables["fairness_pairs"] = from_records(schema, "fairness_pairs", [])
            validate_release(schema, tables)
            rows = {name: value.to_pylist() for name, value in tables.items()}
            _check_membership(rows, frozen_splits[split])
            computed = audit_partition(rows, cutoff)
            counts = quota["partitions"][split]["counts"]
            if any(tables[key].num_rows != count for key, count in counts.items()):
                raise ValueError(f"Frozen quota mismatch for {split}.")
        reported = {
            key: value
            for key, value in manifest["checks"][
                split if not audit_only else "fairness"
            ].items()
            if key != "empirical_support"
        }
        if computed != reported:
            raise ValueError(f"Verification totals differ in {split}.")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=OUTPUTS, default="acceptance")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--generator-config", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    destination = (args.output or ROOT / OUTPUTS[args.profile]).resolve()
    if not destination.is_relative_to(ROOT) or destination == ROOT:
        raise SystemExit("The dataset must stay inside the project.")
    if (
        not args.check
        and args.profile == "acceptance"
        and not destination.is_relative_to(ROOT / ".local")
    ):
        raise SystemExit(
            "Write acceptance data under .local, separately from releases."
        )
    config = load_generator(
        args.generator_config or CONFIGS[args.profile], seed_override=args.seed
    )
    if args.check:
        manifest = check(destination)
    else:
        callback = None
        if os.environ.get("PRISM_BUILD_EVENTS") == "1":

            def callback(event):
                print("PRISM_BUILD_EVENT=" + json.dumps(event), flush=True)

        manifest = build(config, args.profile, destination, progress=callback)
    if not args.check and args.profile == "release":
        from ml.data_generation.report_synthetic_release import publish

        print(f"Dataset report: {publish(destination).relative_to(ROOT)}")
    counts = {
        split: tables["applications"]["rows"]
        for split, tables in manifest["files"].items()
        if split != "audit"
    }
    print(
        encode(
            {
                "profile": manifest["population_profile"],
                "applications": counts,
                "fairness_pairs": manifest["checks"]["fairness"]["pairs"],
                "manifest": str(destination / "manifest.json"),
            }
        )
    )


if __name__ == "__main__":
    main()
