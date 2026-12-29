The current F2 acceptance is recorded under [R114](#r114--trudvsem-search-and-market-comparison-verified). Earlier provider probes are retained as dated results.

### R001 — Development tools and repository baseline

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A1 Verify the local environment, §§ 1.1–1.3, inspect the host and working copy
- Kind — Intermediate
- Action — Checked the clean main branch at `335943f`, the active toolchain and Git exclusions before creating the workspace.
- Outcome — macOS 27.0.1 (26A434) arm64, Xcode 27.0 (27A266a) at `/Applications/Xcode.app/Contents/Developer`, macOS SDK 27.0, Apple Clang 21.0.0, Node.js 26.3.1 arm64, npm 11.16.0, rustc and Cargo 1.97.1 (aarch64-apple-darwin), uv 0.11.23, Git 2.54.0 and Git LFS 3.7.1. Rustfmt and Clippy are installed. The SDK probe returned the version despite sandbox cache warnings. The initial Python 3.12 lookup failed.
- Evidence — `uname -m`, `sw_vers`, `xcode-select -p`, `xcodebuild -version`, `xcrun --sdk macosx --show-sdk-version`, `clang --version`, `node -p 'process.version + " " + process.arch'`, `npm --version`, `rustc -Vv`, `cargo -V`, `rustup component list --installed`, `uv --version`, `git --version`, `git lfs version`, `git check-ignore -v`, `uv python find 3.12 --no-python-downloads`.
- Follow-up — Install and verify the project interpreter in [R002](#r002--project-python-installation).
- Related entries — [001](./DECISIONS.md#001--project-python-installation)

### R002 — Project Python installation

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A1 Verify the local environment, §§ 1.1 and 1.3, provision native CPython
- Kind — Intermediate
- Action — Ran `uv python install 3.12 --no-bin` with project paths for managed Python, cache and temporary files. Resolved the interpreter with downloads disabled and ran it in isolated mode.
- Outcome — CPython 3.12.13 runs natively on arm64. SQLite 3.53.1 and OpenSSL 3.5.7 imported successfully. Git ignores the installation and reported no tracked files matching exclusion rules.
- Evidence — `uv python find --managed-python 3.12 --no-python-downloads`, resolved executable `.local/python/cpython-3.12.13-macos-aarch64-none/bin/python3.12`, assertions on path, implementation, version and architecture, `git ls-files -ci --exclude-standard`.
- Follow-up — Pin the verified versions and check reproducibility.
- Related entries — [R001](#r001--development-tools-and-repository-baseline), [001](./DECISIONS.md#001--project-python-installation)

### R003 — Local environment accepted

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A1 Verify the local environment, §§ 1.1–1.3, confirm prerequisites for the desktop and API workspace
- Kind — Final
- Action — Sourced the shared environment from `docs/` in Bash, verified the selected runtimes and cache paths, compiled and ran a Rust architecture assertion, and checked local storage and Git exclusions.
- Outcome — A1 passed. The pinned Python and Node.js versions match their native runtimes. uv and npm resolve their project paths. The Rust probe compiled and ran as Mach-O arm64 despite Xcode sandbox warnings about file events and the cache directory. All 16 local path probes were ignored. The version files, script and sample environment path remain eligible for tracking. No ignore changes were needed.
- Evidence — [Project paths](../scripts/project_env.sh), [Python pin](../.python-version), [Node.js pin](../.node-version), `bash -n scripts/project_env.sh`, `uv python find --managed-python --no-python-downloads 3.12.13`, `uv cache dir`, `uv python dir`, `npm config get cache`, `rustc`, `file .local/tmp/a1.HyazCCf7/prism_probe`, `git check-ignore`, `git ls-files -ci --exclude-standard`, `df -h .`.
- Follow-up — A2 creates the workspaces, lock files, setup and launch scripts. The window, API health and shutdown checks belong to A2 and have not run. The volume reported 19 GiB available. Recheck capacity before large downloads and training runs.
- Related entries — [R001](#r001--development-tools-and-repository-baseline), [R002](#r002--project-python-installation), [001](./DECISIONS.md#001--project-python-installation), [002](./DECISIONS.md#002--shared-paths-for-project-commands)

### R004 — Bootstrap and locked installation

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Bootstrap Tauri and FastAPI, §§ 1.1–1.3, scaffold the workspaces and install from locks
- Kind — Intermediate
- Action — Queried npm for the scaffolder, generated the React and TypeScript workspace, provisioned Rust 1.97.1, resolved the three lock files and ran the setup script.
- Outcome — The sandboxed npm metadata query returned a DNS error and succeeded with network access. The first Rust command added the pinned toolchain under the user's default rustup home and then returned an error during its self-update step. The project retry set a local rustup home, disabled self-update, and completed successfully. Setup created `.venv/`, installed npm dependencies and fetched Rust crates. npm reported a pending optional fsevents install script. The project environment check passed.
- Evidence — `npm create --yes tauri-app@4.7.5`, `scripts/setup_dev.sh`, `rustup which cargo`, [npm lock](../package-lock.json), [Cargo lock](../Cargo.lock), [Python lock](../uv.lock).
- Follow-up — Verify the application lifecycle and check suite. The initial Python health test emitted a Starlette deprecation warning. The test was updated to use HTTPX's ASGI transport directly.
- Related entries — [003](./DECISIONS.md#003--desktop-and-api-workspace-layout), [004](./DECISIONS.md#004--development-service-lifecycle)

### R005 — First native build and recovery

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Bootstrap Tauri and FastAPI, § 1.1, diagnose the native launch
- Kind — Intermediate
- Action — Started the launcher on the isolated acceptance profile and inspected the first native build.
- Outcome — FastAPI and Vite reached readiness. The native build failed because the template's indexed PNG was incompatible with the Tauri macro, which expected RGBA. The test launcher was stopped and both listeners closed. The compatible template PNG was used as the runtime icon. The original scaffold is preserved locally.
- Evidence — `.local/logs/a2-desktop.log`, `file apps/desktop/src-tauri/icons/icon.png`, `lsof` for ports 52323 and 1420.
- Follow-up — Run the native launch again with Cargo's locked resolution and Tauri's Rust file watcher disabled so build failures reach the supervisor. Vite still reloads frontend changes.
- Related entries — [R004](#r004--bootstrap-and-locked-installation), [004](./DECISIONS.md#004--development-service-lifecycle)

### R006 — Desktop and API bootstrap accepted

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Bootstrap Tauri and FastAPI, §§ 1.1–1.3, verify setup, launch and shutdown
- Kind — Final
- Action — Ran the full check script and launched the corrected build through `scripts/dev.sh` with `PRISM_DEV_PROFILE=a2-acceptance`. Queried the API over HTTP and closed the native window with its macOS close button.
- Outcome — A2 passed. PRISM-AI opened in a native window. The Vite document declared Russian and the API returned HTTP 200 with `{"status":"ok"}`. An accessibility query for a scroll area did not match the native hierarchy. The window title and close button were available. The launcher exited with status 0, Uvicorn completed shutdown and neither loopback port was listening. The acceptance profile remained on disk. Shell syntax, Python lint/format/test, TypeScript lint/format/type checks, Vite build, Cargo fmt/Clippy and the secrets scan passed.
- Evidence — `.local/logs/a2-desktop-retry.log`, `.local/logs/a2-check.log`, `curl` for ports 52570 and 1420, macOS `AXCloseButton`, `lsof`, `file target/debug/prism-ai`, `git check-attr filter` on representative Parquet, model and embedding paths.
- Follow-up — A3 defines the recruitment stages and permitted data at each stage.
- Related entries — [R004](#r004--bootstrap-and-locked-installation), [R005](#r005--first-native-build-and-recovery), [003](./DECISIONS.md#003--desktop-and-api-workspace-layout), [004](./DECISIONS.md#004--development-service-lifecycle)

### R007 — Recruitment workflow reviewed

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A3 Define the recruitment workflow and feature availability, §§ 2.1, 7.1 and 7.2, verify the specification for implementation
- Kind — Final
- Action — Defined participant responsibilities, confirmed inputs and outputs, the application lifecycle, criteria revisions, audit semantics and all five prediction cutoffs.
- Outcome — A3 passed its specification review. Both documentation links resolve. A structural check found the full stage vocabulary, five snapshot rows and six control scenarios. The reviewed cases cover duplicate pairs, valid and invalid skips, late facts, competing commands, criteria revisions and the difference between accepting an offer and starting work.
- Evidence — [Recruitment workflow](./RECRUITMENT_WORKFLOW.md), A3 and § 2.1 in the [plan](./DEVELOPMENT_PLAN.md), `.local/logs/a3-workflow-check.log`, `git diff --check`.
- Follow-up — A4 implements the first schema and tests its migration on fresh SQLite storage. Runtime enforcement remains for the steps that implement persistence, API operations and feature snapshots.
- Related entries — [005](./DECISIONS.md#005--recruitment-stage-transitions-and-concurrency), [006](./DECISIONS.md#006--availability-cutoffs-and-versioned-facts)

### R008 — Initial schema review and test run

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A4 Add the recruitment schema and initial migration, § 2.2, review generated DDL and run focused checks
- Kind — Intermediate
- Action — Generated the initial Alembic draft, reviewed ownership constraints and added the stage-event vacancy and requirement version references. Added append-only triggers and exercised the migration tests.
- Outcome — The focused tests passed. SQLAlchemy warned that the result tuple adapter was deprecated. The test was changed to use rows directly and the duplicate expense case was extended to cover two applications for one vacancy.
- Evidence — [SQLite metadata](../services/api/db/schema.py), [migration](../services/api/db/migrations/versions/0001_initial_recruitment_schema.py), [schema tests](../tests/test_recruitment_schema.py), preserved initial candidate under `.local/profiles/a4-regeneration/`.
- Follow-up — Repeat acceptance against a fresh profile and run the suite with warnings treated as errors.
- Related entries — [007](./DECISIONS.md#007--versioned-sqlite-schema-and-referential-integrity)

### R009 — Initial SQLite migration accepted

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A4 Add the recruitment schema and initial migration, §§ 2.2, 6.5 and 8.1, verify the fresh SQLite database
- Kind — Final
- Action — Applied revision 0001 to a new repository-local SQLite file and ran Alembic's comparison and the project check suite. Exercised the schema, including a downgrade and re-upgrade in a disposable profile.
- Outcome — A4 passed. Alembic reported 0001 at head and no new upgrade operations. Five tests passed with warnings treated as errors, including two distinct vacancies for one candidate, duplicate pair rejection, foreign key checks on two connections, immutable history, candidate deletion and cost deduplication with multiple applications. The full project check also passed.
- Evidence — [Storage ownership and verification](./RECRUITMENT_STORAGE.md), `.local/profiles/a4-acceptance/recruitment.sqlite3`, `.local/logs/a4-migration.log`, `.local/logs/a4-check.log`.
- Follow-up — A5 describes the OpenAPI contract, generates client types and verifies compatibility with schema revision 0001. Application services still need explicit stage transition and retention operations at their implementation stages.
- Related entries — [R008](#r008--initial-schema-review-and-test-run), [007](./DECISIONS.md#007--versioned-sqlite-schema-and-referential-integrity), [008](./DECISIONS.md#008--vacancy-cost-grain-and-time-representation)

### R010 — OpenAPI and example validation

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A5 Publish API contracts and TypeScript types, § 2.3, validate wire schemas before native acceptance
- Kind — Intermediate
- Action — Authored and generated the API types, added synthetic request and response examples, and ran the focused contract tests with warnings treated as errors.
- Outcome — openapi-typescript 7.13.0 generated the client types. The contract contains 37 paths and 55 operations. All 26 example cases passed validation. The complete focused suite of 29 tests also passed, including checks for the readiness schemas and missing or incompatible profiles.
- Evidence — [OpenAPI source](../packages/contracts/openapi.yaml), [examples](../packages/contracts/examples.yaml), [tests](../tests/test_api_contract.py), `npm run contracts:generate`, `.venv/bin/python -m pytest -q -W error tests/test_api_contract.py`.
- Follow-up — Verify the actual Tauri application against a fresh migrated profile and complete full checks.
- Related entries — [009](./DECISIONS.md#009--contract-first-api-and-reproducible-client-types)

### R011 — Local API contract and readiness accepted

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A5 Publish API contracts and TypeScript types, §§ 2.3 and 8.1, verify desktop and API with the migrated schema
- Kind — Final
- Action — Launched the desktop on a fresh acceptance profile, queried the live API, checked the localized readiness text in a captured window, closed the application and checked both service ports. Ran the full check script.
- Outcome — A5 passed. The launcher migrated a fresh profile and the API returned HTTP 200 with API 1.0.0, database 0001 and feature schema features-v1. Model status was not installed, as expected at this stage. The macOS window displayed the successful database status via Tauri IPC. The normal close stopped Vite and the API. All 34 tests, generation drift checks, lint and formatting, Vite build and Rust checks passed.
- Evidence — [API contract guide](./LOCAL_API_CONTRACT.md), `.local/profiles/a5-acceptance/recruitment.sqlite3`, `.local/logs/a5-desktop.log`, `.local/logs/a5-window.png`, `.local/logs/a5-check.log`, `curl` status and `lsof` for the loopback listeners.
- Follow-up — B1 creates the source registry and verifies the project Jupyter kernel. The business routes described in OpenAPI are scheduled for E–G.
- Related entries — [R010](#r010--openapi-and-example-validation), [009](./DECISIONS.md#009--contract-first-api-and-reproducible-client-types), [010](./DECISIONS.md#010--local-readiness-separate-from-model-verification)

### R012 — Desktop branding verified

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Desktop shell follow-up requested by the owner, §§ 1.1, 9.5 and 13, verify the new desktop and macOS icon assets
- Kind — Final
- Action — Generated the prism mark with the built-in ImageGen tool, prepared PNG and ICNS variants, and launched the native app on a disposable development profile.
- Outcome — The graphite and bronze mark displayed above the app title. The ICNS decoded with alpha at tested sizes 16 and 1024 pixels. The first conversion inside the sandbox failed with an invalid iconset message, and the macOS retry succeeded with the same inputs. The readiness message rendered and all 34 tests and build checks passed.
- Evidence — [Original mark](../apps/desktop/assets/prism-ai-icon.png), [ICNS](../apps/desktop/src-tauri/icons/icon.icns), `.local/logs/brand-window.png`, `.local/logs/brand-desktop.log`, `.local/logs/brand-check.log`, `iconutil` and `sips`.
- Follow-up — Verify the installed bundle icon during stage I. Continue B1 source registry and notebook setup.
- Related entries — [R006](#r006--desktop-and-api-bootstrap-accepted), [011](./DECISIONS.md#011--graphite-and-bronze-desktop-identity)

### R013 — New icon confirmed in the macOS Dock

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Desktop shell follow-up, §§ 1.1 and 13, verify the separately rendered macOS Dock tile
- Kind — Final
- Action — Reproduced the stale native asset after the branding change, declared the icon inputs in Cargo's build script, rebuilt and inspected the live Dock tile on the test profile.
- Outcome — Before the fix, the old ICNS was embedded and the new one was absent. After the fix, the rebuilt executable contained the new ICNS and no longer contained the old sequence. The sole PRISM-AI Dock tile displayed the bronze prism. The desktop closed normally and the project checks passed.
- Evidence — [Rust build script](../apps/desktop/src-tauri/build.rs), byte comparison of `target/debug/prism-ai` against the current and previous ICNS, `.local/logs/dock-icon.png`, `.local/logs/dock-desktop.log` and `.local/logs/dock-check.log`.
- Follow-up — Cover the final packaged app again during stage I. Resume B1.
- Related entries — [R012](#r012--desktop-branding-verified), [012](./DECISIONS.md#012--rebuild-the-executable-when-its-icons-change)

### R014 — Official dataset metadata reviewed

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B1 Register sources, § 3.1, check access and origin metadata
- Kind — Intermediate
- Action — Queried the public Kaggle metadata endpoints for all six Kaggle sources and reviewed the publisher references for the workbook, benchmark, market sample, vocabularies and diagnostic corpora.
- Outcome — Six endpoints returned HTTP 200 and JSON. The Employee/HR dataset was version 2 and the other five were version 1. Kaggle records the terms for the fair recruitment dataset as Unknown. Publisher metadata did not list downloadable files in its files arrays. Exact archive contents, dimensions and label semantics remain for the appropriate source checks.
- Evidence — [Source registry](../data/sources/registry.yml), `downloads/kaggle-metadata/2026-12-12/`, linked publisher pages and API URLs.
- Follow-up — Acquire and validate data artifacts in B2 and record any discrepancy by source.
- Related entries — [013](./DECISIONS.md#013--distinguish-publisher-metadata-from-acquired-source-evidence)

### R015 — Local Jupyter installation and kernel probes

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B1 Verify Jupyter, §§ 1.1 and 1.3, install and start the project kernel
- Kind — Intermediate
- Action — Resolved the analysis environment with uv, installed compatible packages, registered the kernel and tried executing a synthetic notebook.
- Outcome — The initial resolution selected turbohtml 1.17.0 without a compatible macOS arm64 artifact. One retry command passed the group flag twice and exited at argument parsing. The corrected 7.16.x nbconvert constraint installed successfully. Kernel registration first fell back to a temporary IPython directory because the local parent was missing. Creating the parent resolved it. The sandboxed execution failed at loopback bind. A permitted local execution succeeded. IPython reported that its local TCP transport was unencrypted.
- Evidence — `.local/logs/b1-analysis-install.log`, `.local/logs/b1-kernel-smoke.log`, `.local/logs/b1-kernel-retry.log`.
- Follow-up — Confirm the saved notebook output and HTML, then run the full check.
- Related entries — [014](./DECISIONS.md#014--keep-notebook-tools-in-the-project-virtual-environment)

### R016 — Source registry and notebook environment accepted

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B1 Register sources and verify Jupyter, §§ 1.1 and 3.1, validate the catalog and real notebook execution
- Kind — Final
- Action — Validated the catalog fields, numbered sources, optional references and uniqueness. Synced the locked analysis group, verified kernelspec resolution and ran a fresh notebook through interactive-kernel execution and a separate export.
- Outcome — B1 passed. The catalog has 17 entries, including all eight numbered sources. JupyterLab 4.6.7, ipykernel 7.4.0 and nbconvert 7.16.6 are locked for the project. The cell ran once under CPython 3.12.13 from .venv and the notebook and HTML contain the expected output. The security scan initially flagged the public SkillSpan revision hash. An inline allowlist on that public identifier resolved the false positive.
- Evidence — [Data and notebook guide](./DATASETS.md), [registry](../data/sources/registry.yml), `.local/notebooks/b1-kernel-smoke/executed.ipynb`, `.local/notebooks/b1-kernel-smoke/report.html`, `.local/logs/b1-check.log`, and the successful retry in `.local/logs/b1-check-retry.log` with 36 tests passing.
- Follow-up — B2 downloads eligible files, pins source artifacts and checks actual data structure. One source has an historical access restriction and several labels have unverified provenance.
- Related entries — [R014](#r014--official-dataset-metadata-reviewed), [R015](#r015--local-jupyter-installation-and-kernel-probes), [013](./DECISIONS.md#013--distinguish-publisher-metadata-from-acquired-source-evidence), [014](./DECISIONS.md#014--keep-notebook-tools-in-the-project-virtual-environment)

### R017 — Registered files acquired

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B2 Register source versions and checksums, §§ 1.3 and 3.2, download originals into project paths
- Kind — Intermediate
- Action — Downloaded the six versioned ZIP archives from the Kaggle endpoints and the pinned HRMD workbook. Added the Huebner v13 dataset and dictionary, SkillSpan files and Ashby report. Used the official ESCO terminology API for the bounded domain sample.
- Outcome — Six archives passed ZIP checks. All six uncompressed sizes matched publisher metadata. HRMD returned 56,805 bytes at its file revision. Eight public ESCO searches returned HTTP 200 with version v1.2.1. The optional GitHub directory probe for FairCV returned HTTP 403.
- Evidence — [Acquisition inputs](../data/sources/acquisitions.yml), `.local/logs/b2-kaggle-download.log` and recorded files under `downloads/`.
- Follow-up — Compare schemas and record acquisition limitations.
- Related entries — [015](./DECISIONS.md#015--preserve-source-files-and-derive-a-row-free-inventory), [016](./DECISIONS.md#016--apply-documented-fallbacks-for-restricted-and-incomplete-references)

### R018 — Availability and schema discrepancies

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B2 Register source versions and checksums, §§ 3.1 and 3.2, distinguish observed structure from published summaries
- Kind — Intermediate
- Action — Inspected actual CSV headers and record counts, the two workbook sheets, SkillSpan serialization and dated public access probes.
- Outcome — Kaggle expected headers matched and its four published row counts matched the sampled versions. HRMD has 500 rows in the recruitment sheet and no explicit shortlist or 90-day retention field. Huebner v13 contains 310 data rows. SkillSpan files are JSON Lines, and its pinned files contain 11,543 total records. The planned XING URL returned HTTP 404. A bounded hh.ru public search returned HTTP 403. The in-app browser host was unavailable for the ESCO form, and the provider page describes confirmation and email delivery. The official English API subset was retrieved instead.
- Evidence — [Inventory and dimensions](../data/sources/inventory.json), [fallbacks](../data/sources/acquisitions.yml), `downloads/xing-recsys-2016/2016/access-response.html`, `downloads/hh-market/discovery/sample.json` and `downloads/esco-en/api-probes/`.
- Follow-up — Carry forward original publisher metadata and use the observed file semantics on B3 and B4.
- Related entries — [R017](#r017--registered-files-acquired), [016](./DECISIONS.md#016--apply-documented-fallbacks-for-restricted-and-incomplete-references)

### R019 — Source inventory accepted

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B2 Register source versions and checksums, § 3.2, verify the acquired versions and tracked evidence
- Kind — Final
- Action — Inventoried source paths, pinned versions, hashes, sizes and table structures. Verified the saved inventory from the local originals and exercised the inventory logic with synthetic fixtures.
- Outcome — B2 passed with 21 verified artifacts across 11 sources. The download and raw directories remain ignored. The initial full check flagged public commit IDs in the generated JSON as hex strings. Recording those version values with a commit prefix resolved the false positive without suppressing the scan.
- Evidence — [Source inventory guide](./DATASETS.md), [acquisitions](../data/sources/acquisitions.yml), [manifest](../data/sources/inventory.json), [inventory checks](../tests/test_source_inventory.py), `.local/logs/b2-check.log` and the successful retry in `.local/logs/b2-check-retry.log`.
- Follow-up — B3 freezes reproducible development and holdout memberships before deriving any distributions or fitting diagnostic models.
- Related entries — [R017](#r017--registered-files-acquired), [R018](#r018--availability-and-schema-discrepancies), [015](./DECISIONS.md#015--preserve-source-files-and-derive-a-row-free-inventory), [016](./DECISIONS.md#016--apply-documented-fallbacks-for-restricted-and-incomplete-references)

### R020 — Source identity and date probes

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B3 Define reproducible source splits, § 7.1, test source-specific identity and time keys
- Kind — Intermediate
- Action — Counted identifiers and normalized text proxies, compared date parsing across plausible formats, and checked the overlap of employee keys across related tables.
- Outcome — The fair recruitment source has 120,000 distinct Candidate_ID values over 121,200 rows and requires grouping. The screening source has 200,000 distinct candidate IDs. Each employee survey and training table had all 3,000 known employee IDs. The applicant table uses a similarly numbered but unlinked namespace. Seven tables have usable date formats for separate temporal diagnostics.
- Evidence — [Split policy](../data/sources/split_policy.yml) and [inventory](../data/sources/inventory.json).
- Follow-up — Freeze memberships and verify every configured group.
- Related entries — [017](./DECISIONS.md#017--freeze-row-grouping-before-profiling)

### R021 — Published SkillSpan overlap

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B3 Define reproducible source splits, § 7.1, diagnose loss of eligible publisher validation
- Kind — Intermediate
- Action — Tested published partitions for exact sentence duplicates and repeated indices. Compared text-only grouping with the union of text and index groups.
- Outcome — Train and test had 177 overlapping exact normalized texts. The first conservative split retained 3,569 test rows and 726 training rows, with no eligible original validation groups. Text-only grouping left more rows but could not rule out the repeated index groups, so it was not selected.
- Evidence — `.local/logs/b3-split-initial.log`, `.local/logs/b3-split-initial.manifest.json`, `.local/source-splits/b3-initial/`.
- Follow-up — Preserve test and assign two validation parts from the surviving development groups.
- Related entries — [018](./DECISIONS.md#018--preserve-the-skillspan-test-and-rebuild-eligible-validation)

### R022 — Source split release accepted

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B3 Define reproducible source splits, §§ 3.2 and 7.1, freeze and verify source partitions
- Kind — Final
- Action — Generated source split v1, verified source checksums and regenerated the memberships and manifest for comparison. Tested connected components, published-test preservation, chronological boundaries and checksum enforcement.
- Outcome — B3 passed. Twelve partition assignments cover 415,271 source records with zero intersections among assigned group IDs. This total includes separate source tables and excluded records. Seven tables have temporal diagnostics. SkillSpan retains 3,569 original test records, 504 training records and two validation folds of 111 records each. Its 7,248 excluded records remain in the original local artifacts.
- Evidence — [Split release manifest](../data/processed/source_splits/v1/manifest.json), `.local/logs/b3-split.log`, `.local/logs/b3-split-repeat.log` and `.local/logs/b3-check.log`.
- Follow-up — B4 must read the locked memberships before fitting profile statistics, transformations or source diagnostic models.
- Related entries — [R020](#r020--source-identity-and-date-probes), [R021](#r021--published-skillspan-overlap), [017](./DECISIONS.md#017--freeze-row-grouping-before-profiling), [018](./DECISIONS.md#018--preserve-the-skillspan-test-and-rebuild-eligible-validation)

### R023 — Profiling inputs and local analysis tools verified

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, §§ 5.1 and 7.1, verify real train inputs and package compatibility
- Kind — Intermediate
- Action — Locked pandas, NumPy, SciPy, scikit-learn, CatBoost, Matplotlib, Seaborn and Plotly. Added the verified fold reader and checked all 12 training memberships. Ran a small synthetic model and plot export.
- Outcome — The first interactive smoke command omitted the inventory argument. The corrected command returned exactly the expected training count for all 12 tables. The contract test distinguishes train, calibration, temporal validation and final test, and rejects a changed membership. Matplotlib built its font cache locally, CatBoost 1.2.10 and LogisticRegression fitted successfully, and synthetic PNG and standalone Plotly HTML outputs were produced. Full source profiles are still pending.
- Evidence — [Verified fold reader](../ml/data_generation/profile_inputs.py), [targeted test](../tests/test_profile_inputs.py), `.local/logs/b4-analysis-dependencies.log`, `.local/logs/b4-input-smoke.log`, `.local/logs/b4-plot-smoke.png`, `.local/logs/b4-report-smoke.html` and `.local/logs/b4-input-check.log`.
- Follow-up — Implement the field mappings, aggregate diagnostics, model evaluation, charts and executed notebook reports before closing B4.
- Related entries — [R022](#r022--source-split-release-accepted), [019](./DECISIONS.md#019--read-each-profiling-fold-through-its-frozen-membership)

### R024 — Profile export and notebook check findings

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, § 5.1, run source profiles and prepare publication
- Kind — Intermediate
- Action — Ran HRMD and pipeline smoke profiles, profiled the complete acquired inventory, executed the first full notebook set and checked generated files.
- Outcome — The first histogram run failed on a NumPy scalar multiplied by a list. Array widths corrected the plot. HRMD date warnings led to explicit parsing of workbook dates. Full runs produced 11 source profiles. Generated notebook cells initially failed the formatting check and Plotly's encoded histogram arrays triggered 34 base64 findings. Adjusted generation so checked notebook formatting and plain numeric plot arrays are produced by the normal commands. The evidence check also found numerical roundoff at the endpoint of four Wilson intervals with an observed rate of 1. The corrected interval includes that endpoint.
- Evidence — `.local/logs/b4-all-first.log`, `.local/logs/b4-all-v2.log`, `.local/logs/b4-notebooks.log`, `.local/logs/b4-check.log`, `.local/logs/b4-secrets.log`, `.local/b4-archive/` and [targeted profile tests](../tests/test_profile_statistics.py).
- Follow-up — Regenerate the release, run its notebooks and recheck the complete artifact set before publication.
- Related entries — [020](./DECISIONS.md#020--publish-aggregates-under-an-explicit-field-policy), [022](./DECISIONS.md#022--make-interactive-reports-self-contained-with-readable-plot-data)

### R025 — Source profile release b4-v4 verified

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, §§ 5.1 and 7.1, accept the published report set
- Kind — Final
- Action — Generated the complete report set from frozen folds, executed the notebooks from clean project kernels, checked file signatures and release links, and compared diagnostic outputs to the previous complete run.
- Outcome — Verified 11 source reports and 11 executed notebooks, with 12 train-only table profiles, two reference snapshots, 12 diagnostics, seven additional temporal evaluations, 149 chart sets and 946 aggregate evidence entries with intervals. Each chart has an adjacent data file, 300 dpi PNG and SVG. The inline JavaScript parsed on all standalone pages. All 12 diagnostic result files matched the prior run byte for byte. Held-out balanced accuracy was 0.500 for both screening models and 0.982 for the fair selection Logistic Regression. HRMD CatBoost MAE was about 877 in the source's unconfirmed currency. These metrics describe recorded source labels.
- Evidence — [Report index](../reports/index.md), [evidence CSV](../reports/source-evidence/b4-v4/source_evidence.csv), [profiling policy](../data/sources/profile_policy.yml), `.local/logs/b4-all-v4.log`, `.local/logs/b4-notebooks-final.log`, `.local/logs/b4-verify-final.log` and `.local/logs/b4-check-final.log`.
- Repository verification — `scripts/check.sh` passed all 49 tests, the frontend and Rust checks, and the secret scan over the complete report set. The staged whitespace check passed.
- Follow-up — Build the technical vocabulary and evaluation corpus on B5. Resolve evidence applicability and generator parameter selection on B6.
- Related entries — [R024](#r024--profile-export-and-notebook-check-findings), [020](./DECISIONS.md#020--publish-aggregates-under-an-explicit-field-policy), [021](./DECISIONS.md#021--compare-source-diagnostics-on-independent-folds), [022](./DECISIONS.md#022--make-interactive-reports-self-contained-with-readable-plot-data)

### R026 — Engineering cards, vocabulary and role partitions checked

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, § 3.3, verify the evidence and preassign evaluation partitions
- Kind — Intermediate
- Action — Recorded dated market card observations and cross-checked the target company identity by tax and registration numbers. Reviewed role vocabulary against the available descriptions. Validated source references and role coverage. Installed the locked local document fixture dependencies.
- Outcome — The initial corpus has 13 public card observations including two indexed snapshots with limited available details, 15 reviewed engineering terms and 36 profiles across six families, two tracks per family and three levels. Development and holdout have 18 profiles each and both are represented in every family and level. Source cards expose inconsistencies between some summaries and detailed requirements, and one channel sales listing shows a platform pay estimate. Compensation and experience assumptions are recorded explicitly. The original source inventory still verifies 21 acquired artifacts. All 49 tests and the repository checks passed.
- Evidence — [Source cards](../data/sources/engineering_cards.yml), [role profiles](../data/config/role_profiles.yml), [engineering terms](../data/config/engineering_skills.yml), `.local/logs/b5-inputs.log`, `.local/logs/b5-inventory-check.log` and `.local/logs/b5-inputs-check.log`.
- Follow-up — Complete the reviewed resume case variants, render the document formats and validate the holdout artifacts before closing B5.
- Related entries — [023](./DECISIONS.md#023--use-a-fixed-set-of-public-market-analogues-for-the-engineering-corpus), [024](./DECISIONS.md#024--freeze-engineering-scenario-partitions-before-rendering-resumes)

### R027 — Resume render and scan readability corrections

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, § 3.3, inspect resume layouts and scan fidelity
- Kind — Intermediate
- Action — Rendered the documents, compared exact extracted fields for text formats and ran native OCR on the raster pages.
- Outcome — Text checks found one long Cyrillic heading clipped in a PDF. A wrapped header fixed the issue and its test covers the long title. The default sandbox returned an error when running Apple Vision. A local retry with access to the operating system service processed all 90 scans. Two evidence excerpts had recall below 0.89 in the first set. Increased body line spacing and raster resolution and reduced the simulated skew. The earlier runs and outputs remain in the ignored project workspace.
- Evidence — `.local/logs/b5-fixture-run-01.log`, `.local/logs/b5-fixture-run-02.log`, `.local/logs/b5-scan-validation.log`, `.local/b5/` and [PDF regression test](../tests/test_engineering_corpus.py).
- Follow-up — Verify and publish the adjusted fixture release with the aggregate report.
- Related entries — [025](./DECISIONS.md#025--render-versioned-resume-fixtures-from-reviewed-evidence-phrases)

### R028 — Engineering resume corpus v1 verified

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, §§ 3.3 and 5.1, accept the annotated corpus and holdout
- Kind — Final
- Action — Reviewed the authored skill evidence, rendered the corpus and checked its file hashes, field expectations, membership and report. Rebuilt independently and compared the results. Used local macOS Vision to check scan legibility.
- Outcome — Verified 360 documents with 90 each in TXT, DOCX, text PDF and image-only PDF. All 270 text-bearing documents preserve their expected fields and evidence excerpts. Local OCR recovered the evidence words and contact identifier on all 90 scans after normalizing spaces, punctuation, letter case, B2B spellings and ё. The corpus contains 240 distinct authored phrases. Each role profile has ten cases covering all five evidence classes. Development and holdout each have 180 documents, with disjoint role profiles, layouts and wording groups, and both split parts contain every family and level. The canonical and repeat releases match byte for byte. The coverage notebook executed in the project kernel.
- Evidence — [Corpus manifest](../data/corpus/engineering/v1/manifest.json), [report index](../reports/index.md#b5--отраслевой-корпус-v1), [case wording](../data/config/engineering_resume_cases.yml), `.local/logs/b5-fixture-release-final.log`, `.local/logs/b5-scan-validation-final.log` and `.local/logs/b5-report.log`.
- Repository verification — `scripts/check.sh` passed 51 tests, static checks, the frontend build and the secret scan. The staged whitespace check passed. Full log in `.local/logs/b5-release-check.log`.
- Follow-up — Use the role parameters on B6 as market-guided scenarios and preserve the holdout for later verification. Exercise the production OCR engine during E3.
- Related entries — [R026](#r026--engineering-cards-vocabulary-and-role-partitions-checked), [R027](#r027--resume-render-and-scan-readability-corrections), [024](./DECISIONS.md#024--freeze-engineering-scenario-partitions-before-rendering-resumes), [025](./DECISIONS.md#025--render-versioned-resume-fixtures-from-reviewed-evidence-phrases)

### R029 — Source measurement compatibility reviewed

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B6 Document evidence for generator parameters, §§ 5.1 and 5.3, run compatibility and calibration checks
- Kind — Intermediate
- Outcome — HRMD train has 350 records and includes 3,738 interviews, 1,819 offers and 1,143 acceptances. Every row has at least one accepted offer and dates of hiring and joining. The recorded posting-to-hire median is 57 days with a 54–62 interval. The recorded hire-to-join median is 8 days with a 7–9 interval. The screening source supplies 102,004, 33,000 and 4,951 month counts within the associate, specialist and senior bands. There are 45 above the configured bands. The pinned Ashby report supplies first-hire medians of 52, 63 and 71 days by seniority and 75 and 60 by technical and business roles. The 200k and fair selection labels met the per-class threshold for isotonic. The recruitment pipeline label used Platt. Calibrated validation-selection AUC was 0.555, 0.999 and 0.578 respectively. These probes left the source test folds untouched and supplied no generator transition probability.
- Evidence — [Recorded measurements](../reports/source-evidence/b6-v1/measurements.json), `.local/logs/b6-hrmd-eligibility.log`, `.local/logs/b6-evidence-smoke.log` and [Ashby publisher report](https://www.ashbyhq.com/talent-trends-report/reports/recruiting-operations-benchmarks-talent-trends).
- Related entries — [026](./DECISIONS.md#026--register-generator-settings-with-bounded-source-transfers), [027](./DECISIONS.md#027--check-source-binary-scores-under-separate-calibration-and-assessment)

### R030 — Generator evidence release v1 verified

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B6 Document evidence for generator parameters, §§ 5.1 and 5.3, release reviewed inputs for Phase C
- Kind — Final
- Action — Built the register from the reviewed settings, frozen input folds, role profiles and publisher evidence. Ran an independent repeat. Checked source and parameter coverage and calibration fallback behavior.
- Outcome — The release records 40 parameter entries, seven external metric entries and treatments for all 18 catalog sources. Two controlled shape transfers are enabled. Every parameter has a basis and a defined population. The CSV and JSON release matched its independent repeat byte for byte. The verifier rejects unregistered settings and changes to released inputs.
- Evidence — [Evidence summary](../reports/source-evidence/b6-v1/summary.md), [parameter CSV](../reports/source-evidence/b6-v1/source_evidence.csv), [manifest](../reports/source-evidence/b6-v1/manifest.json), [policy](../data/config/generator_evidence.yml), `.local/logs/b6-evidence-build.log` and `.local/logs/b6-evidence-repeat.log`.
- Repository verification — `scripts/check.sh` passed all 53 tests, the frontend and Rust checks, and the secret scan. Full log in `.local/logs/b6-check.log`.
- Follow-up — Define the storage schema and target rules on C1 and consume the approved settings when implementing C3.
- Related entries — [R029](#r029--source-measurement-compatibility-reviewed), [026](./DECISIONS.md#026--register-generator-settings-with-bounded-source-transfers), [027](./DECISIONS.md#027--check-source-binary-scores-under-separate-calibration-and-assessment)

### R031 — Parquet list field round-trip corrected

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C1 Define canonical schemas and label configuration, §§ 5.2 and 5.3, verify nested field metadata
- Kind — Intermediate
- Action — Installed locked PyArrow 26.0.1 and wrote the synthetic schema fixture as Snappy Parquet. Compared the returned field names, types and metadata.
- Outcome — The qualification list returned with the Parquet-compliant child name `element` where the initial Arrow schema used `item`. The stored values and role metadata were intact. Aligned the declared schema with the compliant representation and repeated the round trip for all 12 tables.
- Evidence — `.local/logs/c1-schema-smoke.log`, `.local/logs/c1-schema-verified.log`, [analytical schema](../ml/data_generation/analytical_schema.py) and [round-trip test](../tests/test_analytical_schema.py).
- Related entries — [028](./DECISIONS.md#028--use-a-typed-relational-parquet-release)

### R032 — Analytical contract and label definitions verified

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C1 Define canonical schemas and label configuration, §§ 5.2 and 6.1–6.5, accept the schema and metric definitions
- Kind — Final
- Action — Verified the typed storage contract against the B6 register, wrote all declared tables with Snappy and read them back, and checked relational partitioning and as-of feasibility on a small fixture.
- Outcome — All 12 tables retain exact field types, roles, nullability and schema metadata on round trip. A person can apply to two distinct vacancies in one partition. Cross-partition references, naive timestamps, nonfinite scores, future-confirmed documents and measured employment outcomes without a start are rejected. Observed `0.0` and `false` remain distinct from null. The target configuration defines six role KPI windows and bounds and the approved quality weight sets. Cost and duration definitions preserve eligibility, endpoints and denominators.
- Evidence — [Schema](../data/config/analytical_schema_v1.yml), [quality rules](../data/config/quality_labels_v1.yml), [metric rules](../data/config/metric_definitions.yml), `.local/logs/c1-contract-final.log`, `.local/logs/c1-schema-verified.log` and `.local/logs/c1-check.log`.
- Repository verification — `scripts/check.sh` passed all 56 tests, static and frontend checks, and the secret scan. The B6 evidence verifier also passed against the updated project state.
- Follow-up — Implement the configured calculations and validate known-output cases on C2.
- Related entries — [R031](#r031--parquet-list-field-round-trip-corrected), [028](./DECISIONS.md#028--use-a-typed-relational-parquet-release), [029](./DECISIONS.md#029--fix-model-target-windows-and-business-measure-endpoints)

### R033 — Recruitment calculation fixtures verified

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C2 Implement recruitment labels and metrics, §§ 6.1–6.5, verify formulas on known-output cases
- Kind — Final
- Action — Ran the targeted formula cases, checked the hand-computed survival Brier example, and compared concordance against explicit small pairs and a 30,000-row synthetic fixture.
- Outcome — All 13 targeted tests passed. The vacancy cohort totals RUB 22,000 and three confirmed starts. The unfilled vacancy contributes its cost and has no fill duration. The as-of comparison ignores revocations and KPI facts until confirmed. A confirmed exit on day 365 gives negative retention, while a confirmed exit on day 366 gives positive retention. Complete quality is 0.75 in the main fixture. The supported survival Brier example gives 0.05. The first scale command made its comparison threshold too strict for tied risks. Recreated exact within-day ties and checked the analytical expected result across 225,000,000 comparable pairs, obtaining concordance 0.9998333333. This check ran in about 0.08 seconds on the local machine.
- Evidence — [Verified calculation examples](../reports/evaluation/c2/calculation_cases.md), `.local/logs/c2-calculations-first.log`, `.local/logs/c2-survival-scale.log` and `.local/logs/c2-survival-scale-final.log`.
- Repository verification — `scripts/check.sh` passed all 69 tests, the frontend and Rust checks, and the secret scan. The B6 evidence verifier and the C1 analytical contract also passed. Full log in `.local/logs/c2-check.log`.
- Follow-up — Consume the approved settings and label functions when generating the linked synthetic recruitment timeline on C3. Compare fitted models on phase D.
- Related entries — [030](./DECISIONS.md#030--implement-shared-evidence-and-quality-calculations), [031](./DECISIONS.md#031--compute-report-cohorts-and-model-comparisons-from-explicit-inputs)

### R034 — Synthetic membership and application quotas frozen

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C3 Link profiles and generate the synthetic timeline, §§ 5.2 and 5.3, validate entity splits and quota allocation before timeline generation
- Kind — Intermediate
- Action — Generated the acceptance and release membership receipts and repeated both from the locked inputs. Verified the application cap, family quotas, cross-family share and use of development role profiles. Checked source histogram support and the scenario fallback.
- Outcome — The first acceptance allocation could exhaust one randomly selected vacancy's eligible pool. Redrawing the vacancy and candidate under the same family quota corrected the failure and preserved unique pairs. The canonical population now contains 75,000 candidates, 30,000 vacancies and 200,000 unique candidate-vacancy pairs, with 140,000, 15,000, 15,000 and 30,000 applications in the four declared groups. All allocated entities are referenced. Every family has at least 10 percent of each release split, and each split has the approved 17 percent cross-family application share. Both population receipts reproduced exactly. The release reserves 1,200 independent audit pair IDs. The acceptance plan contains 2,400 applications and reserves 60 pair IDs.
- Evidence — [Population receipt](../reports/synthetic/v1/population_manifest.json), [generator configuration](../data/config/generator.yml), `.local/logs/c3-population-acceptance.log`, `.local/logs/c3-population-acceptance-final.log`, `.local/logs/c3-population-release.log` and `.local/logs/c3-population-replay.log`.
- Repository verification — All 72 tests, static checks, the frontend build and the secret scan passed in `scripts/check.sh`. Relative report links and the staged diff check passed.
- Follow-up — Use the frozen assignments to generate persona and vacancy facts, text, recruiting events, potential and observed outcomes, and fairness pair contents.
- Related entries — [032](./DECISIONS.md#032--freeze-synthetic-assignments-before-generating-events)

### R035 — Linked synthetic recruitment timeline generated

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C3 Link profiles and generate the synthetic timeline, §§ 5.2–5.3 and 6.1–6.3, build the first full acceptance fixture
- Kind — Final
- Action — Generated profiles, requirements, Russian documents, match evidence, application events, offers, vacancy costs and potential and observed quality outcomes from the frozen acceptance population.
- Outcome — The first run wrote 45 Parquet files and a manifest. It contains 2,400 unique applications and potential targets, 93 confirmed starts and 27 complete observed Q values. All seven scenarios reached each main partition. The audit table has 60 independent pairs changing only the controlled age field.
- Evidence — `.local/logs/c3-timeline-smoke-01.log`, `.local/c3/timeline-smoke-01` and [generator](../ml/data_generation/build_dataset.py).
- Follow-up — Validate exact membership and repeat the run on C4.
- Related entries — [033](./DECISIONS.md#033--generate-recruitment-evidence-in-operational-order)

### R036 — Acceptance release reproduced byte for byte

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C4 Reproduce the acceptance dataset, §§ 5.2–5.4, verify generated files and edge cases
- Kind — Final
- Action — Generated and independently checked `.local/c3/c4-verified-a` and `.local/c3/c4-verified-b`. Compared all file paths and bytes and saved the manifest, per-file digests and validation summaries.
- Outcome — All 46 files match, including the manifest. The four partitions have 1,680, 180, 180 and 360 applications and disjoint entity membership. The chronological checks cover stage skips, missing attendance, offers, seat capacity and outcome censoring. A first regression-test invocation used the wrong selection partition key. The corrected tests passed and rejected a vacancy role reassignment with a matching file hash, future-confirmed transition evidence and an altered audit pair. The first repository secret scan identified two public Git revisions as potential secrets. The final manifests use an explicit `git:` qualifier for these revision references.
- Evidence — [Validation report](../reports/synthetic/v1/acceptance/validation.md), [replay receipt](../reports/synthetic/v1/acceptance/replay.json), `.local/logs/c4-verified-replay.log` and `.local/logs/c4-regression-tests.log`.
- Repository verification — `scripts/check.sh` passed all 75 tests, static checks, frontend build, Rust checks and the secret scan. B6 evidence, the C1 contract and the frozen release population passed their standalone checks. Full logs are in `.local/logs/c4-verified-check.log` and `.local/logs/c4-contracts.log`.
- Follow-up — Compare five generator methods on a compatible source table in C5. Produce the full 200,000-application dataset on C6.
- Related entries — [034](./DECISIONS.md#034--validate-exact-replay-and-physical-parquet-membership)

### R037 — Five generators compared on development and frozen for holdout

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C5 Compare generators, § 5.4, run and freeze the source development experiment
- Kind — Intermediate
- Action — Installed SDV 1.39.0, CTGAN 0.13.0 and PyTorch 2.15.0 in the optional local analysis environment. Reproduced the 12,000-row source input receipt twice. Fitted five generators over five seeds and evaluated each on the 15,000-row development fold. Saved the classifiers and sample digests.
- Outcome — The conditional DAG and Bayesian network produced the lowest mean numeric KS among the five methods, 0.0106 and 0.0105. The reference CatBoost ROC AUC was 0.5438. The Bayesian network and the conditional DAG reached mean values of 0.5387 and 0.5289. All five TVAE samples generated only positive hiring labels with the fixed settings. An initial run stopped when CatBoost could not train on one class. The updated evaluation preserves the samples, reports their fidelity and records transfer metrics as unavailable. The settings and fitting seeds stayed fixed.
- Verification — The development receipt pins the same fitted artifacts for the test audit. All 75 repository tests and static checks passed. The C5 test fold has not been evaluated with these generators.
- Evidence — [Protocol](../reports/synthetic/v1/generator_comparison/protocol.md), [input receipt](../reports/synthetic/v1/generator_comparison/inputs.json), [development freeze](../reports/synthetic/v1/generator_comparison/development_freeze.json), `.local/logs/c5-five-model-smoke.log`, `.local/logs/c5-five-generator-fit.log`, `.local/logs/c5-development-evaluation.log` and `.local/logs/c5-protocol-check.log`.
- Follow-up — Evaluate the frozen fits on the independent 30,000-row C5 source holdout and document the final release decision.
- Related entries — [035](./DECISIONS.md#035--freeze-a-common-source-table-and-fit-protocol-for-generator-comparison)

### R038 — Frozen source holdout comparison completed

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C5 Compare generators, § 5.4, assess 30,000 reserved rows and select the release generator
- Kind — Final
- Action — Evaluated the already saved development artifacts on the 30,000-row source test fold after committing and publishing the development freeze. Rendered source and synthetic comparisons from the saved aggregates, and executed the analysis notebook.
- Outcome — Average numeric KS is 0.00947 for the conditional DAG and 0.00935 for the Bayesian network. Their source-holdout CatBoost ROC AUC is 0.5300 and 0.5302, respectively. The source baseline is 0.5443. Gaussian Copula reached the lowest categorical divergence. TVAE omitted the negative hiring class and PhD in every seed, so its transfer-classifier metrics are unavailable. The operational DAG and B6 parameters are frozen for C6 under the recorded input hashes.
- Evidence — [Results and charts](../reports/synthetic/v1/generator_comparison/results.md), [holdout aggregates](../reports/synthetic/v1/generator_comparison/holdout.json), [executed notebook](../notebooks/synthetic/generator-comparison-v1.ipynb) and `.local/logs/c5-holdout.log`.
- Repository verification — All 75 tests, static checks, build and secret scan passed. The charts, document links and executed notebook were verified. The holdout evaluator accepted the published freeze and rejected an uncommitted copy. Full log is in `.local/logs/c5-verified-check.log`.
- Follow-up — Generate and independently validate the release of 200,000 applications in C6.
- Related entries — [036](./DECISIONS.md#036--use-the-operational-dag-for-the-200000-application-release)

### R039 — Full synthetic release generated and independently verified

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C6 Release the synthetic dataset, §§ 5.2–5.4, generate, replay and profile the final data
- Kind — Final
- Action — Verified the C5 freeze hashes, generated the canonical release, read the Parquet back through the checker and reproduced it in a separate project directory. Computed training-only fidelity and early score diagnostics, rendered the report and executed the release notebook.
- Outcome — All 46 files including the manifest matched the independent full replay by bytes and SHA-256. There are 75,000 candidates, 30,000 vacancies, 200,000 applications in four disjoint partitions of 140,000, 15,000, 15,000 and 30,000, and 1,200 separate fairness pairs. Training covers 4,684 confirmed starts and 1,633 complete observed Q values. Retention has 1,513 positive, 701 negative and 2,470 unknown outcomes among these starts. Experience band KS ranges from 0.0049 to 0.0153. The largest direction-free ROC AUC among the five initial scores for the train hiring label is 0.5544.
- Evidence — [Release manifest](../data/synthetic/v1/manifest.json), [replay evidence](../reports/synthetic/v1/release/replay.json), [report and charts](../reports/synthetic/v1/release/validation.md), `.local/logs/c6-release-generation.log`, `.local/logs/c6-release-replay.log` and `.local/logs/c6-notebook.log`.
- Repository verification — All 75 tests, static checks, build and secret scan passed. The 45 staged LFS pointers match every release digest and file size. Links, rendered charts and completed notebook outputs were verified. Full repository log is in `.local/logs/c6-check.log`.
- Follow-up — Load and verify this exact release in D1. Build stage-specific model inputs from confirmed evidence and keep the test fold unavailable during selection and calibration.
- Related entries — [037](./DECISIONS.md#037--validate-the-full-release-and-keep-the-synthetic-test-for-model-assessment)

### R040 — Stage availability and chronological development coverage measured

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D1 Implement stage-aware preprocessing, § 7.1, verify the first source-backed feature pass
- Kind — Intermediate
- Action — Checked the full C6 release against its manifest and projected match, screening, assessment, interview and offer snapshots using confirmed facts. Split the train timeline and removed shared people and vacancies from its earlier segment.
- Outcome — Train has 140,000 match, 134,158 screening, 33,447 assessment, 25,687 interview and 9,680 offer snapshots. The chronological split retains 80,301 earlier applications and 21,000 later applications, with 38,699 earlier applications excluded for shared entities. Both validation folds produced stage-specific inputs.
- Evidence — `.local/logs/d1-fit-release.log` and [preprocessing verification](../reports/models/preprocessing/v1/validation.md).
- Follow-up — Apply the final professional-text projection and repeat the full fit.
- Related entries — [038](./DECISIONS.md#038--use-a-common-stage-snapshot-and-train-only-transformations)

### R042 — Baseline benchmark resumed and matched an independent run

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D2 Define baselines and evaluation protocol, §§ 6.4 and 7.2–7.5, check artifact writing, restoration and local resource use
- Kind — Final
- Action — Fitted 50 stage and target baselines from 2,048 train and 1,024 selection rows per stage. Paused after seven atomic model checkpoints, resumed the remaining jobs and compared all model and prediction digests with an independent run. Replaced the deprecated scikit-learn `C` argument with the equivalent `alpha` and repeated the pause and resume check.
- Outcome — All 50 payload and prediction digests match across the original, independent and updated runs. Maximum serialized prediction error is 0. Resumption rejected a checkpoint with an altered metric. The final resumed command took 20.4 seconds and used about 869 MiB of peak resident memory. A batch of 512 rows had the lowest measured matrix prediction time. The benchmark used train and validation selection only. The final synthetic test remains reserved for the fixed model evaluation.
- Evidence — [Protocol](../reports/models/baseline/v1/protocol.md), [validation report](../reports/models/baseline/v1/validation.md), [benchmark metrics](../reports/models/baseline/v1/benchmark.json), `.local/logs/d2-baseline-benchmark.log` and `.local/logs/d2-baseline-verified.log`.
- Repository verification — All 79 tests, lint, formatting, contract checks, desktop build, Rust checks and the secret scan passed. The release validation command and baseline chart links were checked. Full log is in `.local/logs/d2-check.log`.
- Follow-up — Run the full multiseed stage and target comparison on D3, including the chronological diagnostic and neural model.
- Related entries — [039](./DECISIONS.md#039--fix-baseline-comparators-selection-splits-and-model-acceptance-criteria)

### R043 — Native model stack and full development inputs verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.1–7.2, configure native dependencies and validate text and matrix contracts
- Kind — Intermediate
- Action — Installed the locked training group, diagnosed the XGBoost dynamic library failure, installed pinned OpenMP within the project and repeated native fitting checks. Verified the pinned E5 download and ran offline Metal embedding for synthetic engineering texts. Built the three neural architectures, checked their gradients and prepared all ten stage and fold matrices through D1.
- Outcome — XGBoost, LightGBM and CatBoost fit and predict locally. Optuna reopened a two-trial local SQLite study. MLP, FT-Transformer and multitask FT-Transformer passed forward and backward checks on CPU and Metal. The local E5 fixture produced 768-dimensional vectors and cosine scores of 0.8567 and 0.8264 for the two engineering examples. Matrix row counts match D1, with separate arrays for potential and observed targets. The E5 development cache is running with per-shard checkpoints.
- Full baselines — Fitted and verified the 50 baseline artifacts on the full train and validation selection. Ridge MAE for Q is 0.1703 on 15,000 match snapshots and 0.1400 on 1,031 offer snapshots. The stage sample populations differ. The full input matrices and baseline artifact digests agree with their manifests. [Full baseline results](../reports/models/training/v1/full-baselines.json)
- Evidence — [Environment and inputs](../reports/models/training/v1/environment.md), `.local/logs/d3-native-and-neural-smoke.log`, `.local/logs/d3-e5-acquire.log`, `.local/logs/d3-e5-smoke.log` and `.local/logs/d3-stage-data.log`.
- Repository verification — All 81 tests, static checks, desktop build, Rust checks and the secret scan passed. The pinned files, native smoke, report paths and ten matrix checksums were verified. Full log is in `.local/logs/d3-foundation-check.log`.
- Follow-up — Complete the local vector cache and run the full classical and neural comparisons on the development matrices.
- Related entries — [040](./DECISIONS.md#040--pin-the-native-training-stack-and-the-offline-multilingual-encoder)

### R044 — Approved acceptance scope aligned with phase I

- Date and phase — 2026-12-12, phase D
- Step and plan reference — Owner's scope clarification during D3, §§ 14–16
- Kind — Final
- Outcome — The roadmap now ends at I4 for the approved scope. The separate phase J package is labeled as reference. The product checks and evidence required within phases A–I remain part of acceptance.
- Evidence — [Roadmap](./DEVELOPMENT_PLAN.md#14-последовательность-завершения-проекта) and [acceptance criteria](./DEVELOPMENT_PLAN.md#15-определение-готового-prism-ai).
- Related entries — [041](./DECISIONS.md#041--apply-the-owners-scope-through-phase-i)

### R045 — First full classical trials and additional development diagnostics verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.3–6.4 and 7.1–7.4, run the offer comparison and verify supporting experiments
- Kind — Intermediate
- Action — Ran 30 Optuna trials in each of the four classical libraries for offer-stage Q and refitted each selection with five seeds. Verified the neural checkpoint recovery on a small local fixture. Measured vacancy forecasts, chronological sensitivity, paired stage differences, three additional weight groups, survival support and professional evidence matching.
- Outcome — All four offer studies resumed after five completed trials and finished their full schedules. The lowest offer study MAE was 0.13984 for LightGBM on the 1,031-row selection cohort. The time diagnostic fitted earlier-only preprocessing and removed stage snapshots confirmed after the boundary. Huber vacancy cost and duration MAE on the offer cohort were RUB 7,448 and 21.21 days. Survival selection has 96 exits for the full start cohort, below the 100-event requirement. B5 holdout ROC AUC is 0.956 for TF-IDF and Linear SVM and 0.771 for the E5 cosine score. The full classical sweep and local E5 caching are still running.
- Evidence — [Development checks and artifact digests](../reports/models/training/v1/development_checks.md), `.local/logs/d3-classical-offer-q.log`, `.local/logs/d3-neural-trainer-smoke.log` and `.local/logs/d3-temporal.log`.
- Observed-case check — The neural runner retained 41 train and 40 validation examples with at least one observed target in the small fixture. It restored the optimizer and resumed the second epoch. Evidence in `.local/logs/d3-neural-observed-smoke.log`.
- Repository verification — All 82 tests, frontend and Rust checks and the secret scan passed. A separate five-stage fixture reproduced an exact 0.05 paired MAE change for all five seeds. The whole-repository log is in `.local/logs/d3-methods-check.log`.
- Follow-up — Monitor the remaining classical studies, finish verified E5 vectors and run the full neural schedule on the frozen matrices.
- Related entries — [042](./DECISIONS.md#042--preserve-resumable-full-studies-and-compare-only-supported-outcomes)

### R041 — Stage preprocessing replay and evidence guards verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D1 Implement stage-aware preprocessing, §§ 5.4 and 7.1–7.2, verify transformations and local inference parity
- Kind — Final
- Action — Repeated the full development preprocessing fit from synthetic-v1 with the professional text projection enabled. Reopened and compared both preprocessor JSON files and manifests. Transformed both validation folds with the train parameters.
- Outcome — Both files matched by SHA-256 across runs. Four focused tests cover late and tied facts, stage fallback, numeric zero and missing masks, unseen categories, grouping across the time boundary and explicit personal text. The same functions build and transform both offline and local prediction snapshots. No test facts were used to fit the preprocessors.
- Evidence — [Manifest](../reports/models/preprocessing/v1/manifest.json), [verification report](../reports/models/preprocessing/v1/validation.md), `.local/logs/d1-verified-replay.log` and [regression tests](../tests/test_stage_features.py).
- Repository verification — All 79 tests, lint, formatting, contract checks, desktop build, Rust checks and the secret scan passed. Full log is in `.local/logs/d1-check.log`.
- Follow-up — Freeze the baseline and selection protocol and run the model artifact smoke test on D2.
- Related entries — [038](./DECISIONS.md#038--use-a-common-stage-snapshot-and-train-only-transformations)

### R046 — Development text cache and comparison reports verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.2 and 7.5, verify text inputs and render model diagnostics
- Kind — Intermediate
- Action — Verified the 768-dimensional E5 cache against all ten frozen stage matrices. Ran the report generator on the complete baseline and vacancy outputs, two completed classical studies and one completed multihead fit. Checked the complete-report guard on that same roster, and verified the report index insertion against a local fixture.
- Outcome — All 27 shards passed verification. The cache contains 52,677 unique resume vectors and 432 vacancy vectors. The report rendered 95 comparison rows and 85 SVG charts. All 146 listed output hashes matched. The complete-report command rejected the incomplete roster before creating report files.
- Metric checks — NDCG at 1, 3, 5 and 10 matched the shared implementation on the offer forecast and its tied-score control to within 1e-12. Across seven completed multihead fits the independent Q recomputation had maximum absolute difference 1.1920929e-7, within the recorded float32 tolerance. Paired plots matched the direction of the known 0.05 bootstrap fixture at all four transitions.
- Repository verification — All 82 tests, Python and frontend checks, the desktop build, Rust checks and secret scans passed. The report check log is `.local/logs/d3-development-report-check.log`.
- Evidence — [Verified cache manifest](../reports/models/training/v1/e5-development-cache.json), [report procedure](../reports/models/training/v1/development_checks.md), `.local/d3/reports/selection-verification-02/manifest.json` and `.local/logs/d3-incomplete-report-guard.log`.
- Follow-up — Complete the running classical and neural schedules, then publish the full development comparison before selecting and calibrating the release weights.
- Related entries — [043](./DECISIONS.md#043--publish-model-diagnostics-from-verified-selection-predictions)

### R047 — Fit histories, cohort metrics and portable checkpoint replay audited

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.1, 7.2 and 7.5, audit development fit evidence
- Kind — Intermediate
- Action — Audited the 60 completed classical studies and nine completed neural fits available at the snapshot. Verified their task and split receipts, classical parameter schedules, selected neural epochs, outcome support and primary metrics overall and by role. Completed the observed-outcome smoke fit from its checkpoint and checked the result using the same auditor.
- Outcome — All checked fits matched. The observed-outcome fixture had 41 eligible training rows and 40 selection rows. The audited selection supports were 27 for P, 21 for R12, 35 for A, 37 for V and 15 for Q. The selected weights were from epoch nine. The focused tests caught modified role scores and a reported improvement after stopping patience had expired.
- Checkpoint replay — Reloaded a Metal-trained offer model on CPU with the verified E5 cache. Across 1,031 selection rows and five outputs, the largest absolute difference was 1.78814e-7 against a 5e-6 tolerance. [Replay receipt](../reports/models/training/v1/offer-checkpoint-replay.json)
- Paired result — On the 1,031 selection applications with both stages, offer Q MAE was 0.003012 above interview MAE for the predeclared seed. The 95% paired bootstrap interval for the increase was 0.001732–0.004270. [Paired receipt](../reports/models/training/v1/interview-offer-release-seed.json)
- Rejection checks — Using copies of real completed runs, rejected a duplicate classical seed and a changed neural Brier score with the original prediction and weight hashes. All 84 tests, frontend and Rust checks, the desktop build and the staged secret scan passed.
- Evidence — `.local/d3/experiment-inventory-06.json`, `.local/d3/audit-observed-v1/audit.json`, `.local/logs/d3-inventory-inconsistent-artifacts.log` and `.local/logs/d3-strict-inventory-check.log`.
- Follow-up — Complete all remaining fit schedules and verify the full paired reports before selecting the model release.
- Related entries — [044](./DECISIONS.md#044--replay-outcome-metrics-and-fit-selection-before-publishing-the-d3-comparison)

### R048 — Interview and offer compared on a shared cohort across five seeds

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.4 and 7.2, compare the completed interview and offer model cohort
- Kind — Intermediate
- Action — Matched the five interview and five offer models on the same 1,031 validation selection applications. Verified Q labels across the stage snapshots and reused the frozen paired bootstrap protocol.
- Outcome — The mean interview MAE minus offer MAE was −0.000786 with a sample standard deviation of 0.003837. Offer error was lower on two seeds and higher on three. One seed interval included zero.
- Evidence — [Five-seed paired metrics and bootstrap intervals](../reports/models/training/v1/interview-offer-five-seeds.json) and `.local/logs/d3-interview-offer-paired-seeds.log`.
- Follow-up — Compare the remaining neighboring stages when their five seeds finish.

### R049 — Aligned efficiency costs, duration and quality on development fills

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.3–6.4 and 7.2, evaluate the combined efficiency forecast
- Kind — Intermediate
- Action — Evaluated composite efficiency on the same vacancy snapshots as fitted cost and duration. Verified historical references against the direct implementation and reported potential and observed quality scenarios separately.
- Outcome — The index stored 4,304 usable historical intervals across the 17,350 cost-covered training vacancies scanned. All 11 sampled real reference queries matched the direct function. Preview charts and metrics reproduced the five confirmed-fill cohorts. Selection-time reference coverage ranged from 382 of 433 match snapshots to 412 of 433 offer snapshots. The independently computed offer metrics matched both outcome types for all five seeds within 1e-12 MAE.
- Model comparison — On the offer cohort with a historical reference, seed 20261030 with Huber components reached 0.063356 potential efficiency MAE. Ridge quality with Ridge vacancy components reached 0.064021 on the same cohort. The preview includes five MTL seeds for interview and offer, two for assessment and baseline scenarios for every stage.
- Repository verification — All 86 tests, frontend checks, the desktop build and Rust checks passed. The complete-report guard rejected the incomplete match stage. All ten preview charts parsed as SVG and the five vacancy cohort sizes matched the cost and duration experiment.
- Evidence — [Efficiency metrics](../reports/models/training/v1/efficiency-development.json), `.local/d3/efficiency-selection-v2/`, `.local/logs/d3-efficiency-history-replay.log` and `.local/logs/d3-efficiency-formula-replay.log`.
- Follow-up — Run the complete efficiency comparison as part of the full D3 report after the remaining neural fits complete.
- Related entries — [045](./DECISIONS.md#045--evaluate-combined-efficiency-on-the-same-confirmed-vacancy-snapshot)

### R050 — Paired outcome metrics verified for interview and offer

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.4 and 7.2, verify paired head-level metrics and coverage
- Kind — Intermediate
- Action — Compared five outcomes across the five fitted interview and offer seed pairs. Rendered the changes in MAE, RMSE, Brier, PR-AUC and calibration error with paired bootstrap intervals.
- Outcome — Verified 25 comparisons on 1,031 shared applications, 60 intervals, ten fit manifest hashes and twelve SVG charts. All five original Q MAE estimates and intervals matched exactly. Mean Brier improved by 0.000087 for R12 and 0.000077 for A. Mean PR-AUC decreased by 0.00116 and 0.00343 respectively.
- Repository verification — All 89 tests passed. The paired evaluator rejected an updated checksum with a changed R12 label and rejected a non-neighboring `match` to `offer` request.
- Scale check — Replayed the R12 logistic baselines for matching and screening on 14,193 shared applications. The paired evaluator completed 1,000 draws for each of the three binary metrics in 14.10 seconds. Evidence in `.local/d3/paired-bootstrap-full-cohort-smoke-v1.json` and `.local/logs/d3-paired-bootstrap-full-cohort-smoke.log`.
- Evidence — [Paired outcome metrics](../reports/models/training/v1/interview-offer-head-metrics.json), `.local/d3/interview-offer-outcomes-v2/figures`, `.local/logs/d3-paired-component-artifacts-v2.log` and `.local/logs/d3-paired-component-label-guard.log`.
- Follow-up — Generate all four checkpoint comparisons when the stage-specific MTL fits are complete.
- Related entries — [046](./DECISIONS.md#046--pair-individual-model-outcomes-across-neighboring-checkpoints)

### R051 — Parallel CPU MLP schedule started and the offer fits verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, run the direct MLP comparison on local resources
- Kind — Intermediate
- Action — Measured the largest MLP stage on CPU, paired the full CPU schedule with the working Metal and classical processes, and reduced the loader's peak memory footprint by filling one final embedding matrix from the checked shards.
- Outcome — The two-epoch, 140,000-row pilot took 38.44 seconds. The independent loader check matched all 53,110 rows and key positions byte for byte. The measured loader peak dropped from 747,144,416 to 420,283,328 bytes. Verified the retained pilot checkpoint against its copy for the full matching run.
- Model results — Verified five completed CPU offer fits. The mean Q MAE on 1,031 selection rows was 0.140428 with sample standard deviation 0.000684. The corresponding five Metal MTL fits averaged 0.141493. The full MLP schedule continued with interview fits.
- Repository verification — All 91 tests passed. The scheduling check skipped 25 completed CPU entries and rejected a Metal receipt in the CPU schedule. The inventory rejected inconsistent device metadata within one comparison group.
- Evidence — [Runtime measurements and audited MLP results](../reports/models/training/v1/local-mlp-execution.json), `.local/logs/d3-mlp-cpu-full.log`, `.local/logs/d3-mlp-parallel-check.log` and `.local/logs/d3-device-consistency-guard.log`.
- Follow-up — Finish the remaining CPU fits and verify the complete MLP schedule with the other D3 results.
- Related entries — [047](./DECISIONS.md#047--run-the-full-mlp-comparison-on-the-cpu-alongside-metal-training)

### R052 — Full synthetic document matching benchmark verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, compare document pair matching against resolved mandatory evidence
- Kind — Intermediate
- Action — Fitted the lexical baseline on 77,010 labeled training pairs. Compared TF-IDF with Linear SVM, TF-IDF cosine and offline E5 cosine on 8,412 labeled selection pairs. Reported six role families, missing texts and exact text overlap.
- Outcome — Over 1,786 eligible vacancy groups, NDCG@10 was 0.90968, 0.89668 and 0.83396, respectively. Overall ROC AUC was 0.68289, 0.56695 and 0.44177. Among 7,756 pairs with unseen resume text, ROC AUC was 0.67569, 0.56580 and 0.44587. The experiment used 154.54 seconds on the local Mac while the scheduled fits continued.
- Verification — Reopened the hash-verified TF-IDF/SVM artifact and independently reproduced ROC AUC and vacancy NDCG@10. Verified the coverage and document identity counts. All unresolved mandatory evidence remained unavailable as a class label.
- Repository verification — All 94 tests, frontend and Rust checks and the desktop build passed. The ranking test matched the reference implementation for tied scores at three cutoffs. Re-rendering the saved metrics reproduced the SVG elements with clean line endings and numeric cutoff order.
- Evidence — [Metrics](../reports/models/training/v1/matching-documents.json), [ranking curves](../reports/models/training/v1/matching-documents-ranking.svg), `.local/d3/matching-documents-v1/tfidf-svm.joblib`, `.local/logs/d3-matching-documents-v1.log` and `.local/logs/d3-document-matching-replay.log`.
- Related entries — [048](./DECISIONS.md#048--benchmark-matching-on-full-resume-and-vacancy-documents)

### R053 — Chronological development diagnostics and assessment-to-interview metrics verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.4, 7.1 and 7.2, verify chronological cohorts and compare neighboring checkpoints
- Kind — Intermediate
- Chronological verification — Matched the seven dated source membership hashes and row counts to the B3 manifest. Verified that the early and late groups had no overlap, that the original source test rows were outside their temporal folds, and that the B4 temporal model counts agreed with the assigned cohorts. Verified the synthetic release hash and checked that the temporal report covers all five checkpoints. The synthetic train fold yielded 80,301 earlier applications, 21,000 later applications and 38,699 applications excluded for shared candidates or vacancies.
- Stage comparison — Matched 1,274 applications with both checkpoints and reported separate coverage for 3,540 assessment and 2,695 interview snapshots. Mean Q MAE decreased by 0.00452 across five seeds, and four of the five paired 95% intervals were above zero. Mean P MAE decreased by 0.00996. For R12 and A, the mean Brier score decreased by 0.00053 and 0.00055, with all five intervals for each including zero.
- Verification — Recomputed 60 paired point estimates from checksummed prediction arrays and independently aligned application IDs. Verified 60 interval bounds, ten fit manifest hashes, ten prediction file hashes and twelve SVGs. Both boundary-tie and group-isolation tests passed.
- Evidence — [Chronological cohort counts and source report links](../reports/models/training/v1/development_checks.md#временная-проверка), [paired head metrics](../reports/models/training/v1/assessment-interview-head-metrics.json), `.local/d3/assessment-interview-outcomes-v1/figures`, `.local/logs/d3-temporal-evidence-replay.log` and `.local/logs/d3-assessment-interview-replay.log`.
- Follow-up — Compare matching to screening and screening to assessment once the corresponding five MTL fits are complete.
- Related entries — [R025](#r025--source-profile-release-b4-v4-verified), [046](./DECISIONS.md#046--pair-individual-model-outcomes-across-neighboring-checkpoints)

### R054 — Observed-outcome baselines fitted on labeled rows

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, fit and verify baselines for the observed-label experiment
- Kind — Intermediate
- Action — Fitted 50 dummy and linear baselines over five checkpoints and five observed targets. Used only rows with an available value for the target during training and scoring. Added an observed series to the development report using the same stage matrices as the masked neural runs.
- Outcome — At the offer checkpoint, 1,633 training and 184 selection applications had all observed Q components. Ridge MAE was 0.14139 and the median baseline MAE was 0.15992. At assessment, 791 and 94 applications had observed Q and the corresponding errors were 0.13663 and 0.14076. Coverage and model metrics for each component are recorded separately.
- Verification — Recomputed the primary metric and checked labeled support and role totals for all 50 observed baselines. Checked the 50 prediction charts and verified that refitting the potential baselines reproduced all 50 metrics and artifact files exactly. The report rejected a potential manifest passed as the observed comparator and rejected a changed metric in an observed receipt.
- Repository verification — All 95 Python tests, frontend lint and contracts, the desktop web build and Rust checks passed.
- Evidence — [Observed baseline metrics](../reports/models/training/v1/observed-baselines.json), `.local/d3/observed-baselines-v1`, `.local/d3/observed-baselines-diagnostics-v1`, `.local/logs/d3-observed-baseline-diagnostics-v1.log`, `.local/logs/d3-potential-baselines-replay-v1.log`, `.local/logs/d3-baselines-checked-report-replay.log` and `.local/logs/d3-observed-baselines-repository-check.log`.
- Follow-up — Include the observed neural comparison on these cohorts in the complete development report.
- Related entries — [049](./DECISIONS.md#049--fit-a-baseline-on-each-available-observed-outcome)

### R055 — Quality-weight sensitivity verified for Ridge and completed MTL stages

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.2 and 7.2, evaluate the alternative quality-weight configurations
- Kind — Intermediate
- Action — Refit and saved the 15 Ridge models for the three alternative formulas across all five stages. Reweighted the four heads of 15 completed MTL fits at assessment, interview and offer. Compared tied leader sets within each vacancy and computed ranking metrics against both kinds of relevance.
- Outcome — The alternative Ridge variants changed the leader sets of 0.27% to 2.56% of comparable vacancies, depending on stage and formula. The largest count was 56 of 2,189 screening vacancies under equal weights. For potential-Q MTL fits, the five-seed mean change ranged from 0.30% to 1.17% over the three completed stages and three formulas.
- Verification — Reopened 15 fitted Ridge artifacts and independently reproduced each own-target MAE, NDCG@10 and leader count. The previous paired results and canonical relevance metrics matched exactly. Independently checked the leader sets for 45 MTL rankings and verified the canonical score formula against the saved predictions.
- Repository verification — All 96 Python tests, frontend lint and contracts, the desktop web build and Rust checks passed. The comparison command rejected an observed manifest in place of the canonical baseline.
- Evidence — [Ridge results and artifact hashes](../reports/models/training/v1/stage-diagnostics.json), [MTL metrics by seed](../reports/models/training/v1/quality-weights-mtl.json), `.local/d3/stage-comparison-v2/sensitivity`, `.local/logs/d3-stage-comparison-v2-replay.log` and `.local/logs/d3-mtl-weight-sensitivity-v1.log`.
- Follow-up — Complete the MTL weight comparison at screening and matching from the remaining model runs.
- Related entries — [050](./DECISIONS.md#050--measure-how-alternative-quality-weights-change-vacancy-rankings)

### R056 — Complete report publication tested and observed CPU pilot checkpoint verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.2 and 14, prepare report publication and measure the observed schedule
- Kind — Intermediate
- Report publication — Added local staging and serialized registration. An injected failure to replace the index kept its original content and restored the staged report directory. A retry published the report and registered its relative link in the D3 section. The full command rejected an incomplete comparison before creating a staging or publication directory.
- CPU pilot — Verified two epochs on the 4,157 training and 451 selection applications with at least one observed offer target. The local CPU run took 60.73 seconds including startup. The epoch durations were 23.18 and 20.32 seconds. The checkpoint saved both epoch records and 72 optimizer entries. A continuation is queued after all 25 planned CPU MLP receipts are present.
- Metal run — The first full screening MTL fit used 134,158 train and 14,193 selection records. It finished in 2,449.36 seconds after 24 epochs, with epoch 14 selected by validation loss. The inventory verified the receipt, prediction metrics and role counts. Q MAE was 0.16296 for seed `20261030`.
- Repository verification — All 97 Python tests, frontend and Rust checks and the desktop web build passed.
- Evidence — [Complete report command](../reports/models/training/v1/development_checks.md), `.local/d3/observed-cpu-pilot-v1`, `.local/d3/first-screening-mtl-v1.json`, `.local/logs/d3-screening-first-mtl-audit.log`, `.local/logs/d3-observed-cpu-pilot-v1.log`, `.local/logs/d3-observed-cpu-completion-queued.log`, `.local/logs/d3-publication-gate-check-v1.log` and `.local/logs/d3-publication-repository-check.log`.
- Follow-up — Confirm the CPU pilot's completed runtime and metrics, and publish the full report after the scheduled comparisons pass verification.
- Related entries — [051](./DECISIONS.md#051--stage-the-complete-comparison-before-registering-it), [052](./DECISIONS.md#052--measure-the-observed-outcome-transformer-on-the-cpu-after-mlp)

### R057 — Project CLI training resumes and screening MLP comparison verified

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.2 and 7.5, expose project commands and verify the screening fits
- Kind — Intermediate
- Training CLI — Ran and resumed `train classical` and `train neural` from the project environment. The same Optuna database contained three completed trials and 27 pending trials from the frozen schedule. The same neural checkpoint contained both epochs and all 72 optimizer entries. Verified help for the D2 command and each new command.
- Evaluation CLI — The full command rejected an incomplete comparison. The partial command used the same validation selection inputs and wrote its report locally. Verified the two 50-row baseline series and all 251 report checksums.
- Screening MLP — The inventory verified five CPU fits on the shared 14,193-row selection cohort. Mean Q MAE was 0.16457 with sample standard deviation 0.00090. Ridge MAE was 0.17058, and the first completed screening MTL fit had MAE 0.16296 for seed `20261030`.
- Repository verification — All 97 Python tests passed. The project CLI passed lint and formatting checks. Evidence in `.local/logs/d3-project-cli-tests.log`.
- Evidence — [Project training commands](../reports/models/training/v1/environment.md#команды-обучения-d3), `.local/logs/d3-project-cli-verification.log`, `.local/logs/d3-project-cli-evaluate.log`, `.local/logs/d3-project-cli-report-replay.log`, `.local/d3/reports/project-cli-development-v1` and `.local/d3/screening-mlp-comparison-v1.json`.
- Follow-up — Verify the matching model sweep and use the complete development roster for evaluation.
- Related entries — [053](./DECISIONS.md#053--route-development-training-and-evaluation-through-the-project-cli)

### R058 — Training stopped with reusable artifacts and product work resumed

- Date and phase — 2026-12-12, phases D–E
- Step and plan reference — § 14, owner-directed transition from D3 to independent E1 work
- Kind — Intermediate
- Outcome — Stopped the three training workers and the two queued supervisors for the full report and the CPU pilot. Verified that the active worker processes had exited. The local directories retained 79 completed classical studies, 39 completed neural fits, current checkpoints and the Optuna database for the interrupted study.
- Follow-up — Continue the independent product stages. The owner will resume training before the model-dependent evaluation and release checks.
- Related entries — [054](./DECISIONS.md#054--continue-product-work-with-model-dependent-checks-deferred)

### R059 — Native session and recoverable profile startup verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue, §§ 2.3 and 8.1, start a private profile and protect the native transport
- Kind — Intermediate
- Outcome — Started the native desktop executable and loopback API on a clean profile. Readiness reported revision `0001`. An unauthenticated business request returned `401`, and a browser-originated request returned `403`. The profile test retained a database row after closing and reopening the lock. The failed migration test retained both the original database and its recovery snapshot.
- Repository verification — 33 focused Python tests, the native path test, Rust Clippy, frontend lint, contract type checks and the desktop web build passed. Tests covered request size and authorization.
- Evidence — [Local profile and API tests](../tests/test_local_profile.py), `.local/logs/e1-foundation-desktop.log` and `.local/profiles/e1-foundation`.
- Follow-up — Add durable job state and the first authenticated domain operations.
- Related entries — [055](./DECISIONS.md#055--bind-the-local-api-to-a-native-session-and-lock-each-profile)

### R060 — Durable queue and profile upgrade verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue, § 8.2, persist, recover and display local jobs
- Kind — Intermediate
- Outcome — The authorized job API lists, retrieves, cancels and retries saved jobs. The tests verified idempotent replay, changed-input conflicts, scoped pagination, interrupted jobs and a cancelled attempt that could not commit a database write. A second attempt committed its result and the intended write together.
- Upgrade evidence — The existing native development profile reported readiness at schema revision `0002` and preserved a pre-migration SQLite snapshot. A `0001` fixture with an in-progress job retained the record and exposed it for retry after migration.
- UI verification — The desktop queue built successfully and the native application process started. The accessibility tool did not expose the development binary by app name, so visual acceptance remains pending.
- Repository verification — 102 Python tests, frontend lint, contract and type checks, the desktop web build and Rust Clippy passed.
- Evidence — [Queue lifecycle tests](../tests/test_local_jobs.py), `.local/logs/e1-queue-upgrade-desktop.log` and `.local/logs/e1-queue-repository-check.log`.
- Follow-up — Implement vacancy, candidate and application operations on the local transport.
- Related entries — [056](./DECISIONS.md#056--persist-job-attempts-and-commit-job-results-with-local-writes)

### R061 — Local persistence and authorized API verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue, §§ 2.3 and 8, accept the local foundation
- Kind — Final
- Outcome — Verified a clean profile startup, a protected native API transport, a retained profile across restarts, a recoverable schema upgrade, and durable local job state. The vacancy service exercised the same session and transactional write path against the current schema.
- Evidence — [Profile checks](../tests/test_local_profile.py), [job lifecycle checks](../tests/test_local_jobs.py), [vacancy persistence integration test](../tests/test_local_vacancies.py), `.local/logs/e1-foundation-desktop.log` and `.local/logs/e1-queue-upgrade-desktop.log`.
- Related entries — [055](./DECISIONS.md#055--bind-the-local-api-to-a-native-session-and-lock-each-profile), [056](./DECISIONS.md#056--persist-job-attempts-and-commit-job-results-with-local-writes)

### R062 — Vacancy workspace and requirement history implemented

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E2 Build the recruiter workspace and application flow, § 9.2, create the vacancy workspace
- Kind — Intermediate
- Outcome — Added the vacancy list, status and archive filters, create and edit forms, lifecycle actions and requirement history. The API integration test exercised idempotency, Cyrillic search, literal wildcard searches, immutable versions, stale edits, lifecycle events and profile reopen. All 103 Python tests, frontend lint, type checks and the desktop web build passed.
- UI verification — The native preview started against a fresh profile. Computer interaction timed out before returning a window state. End-to-end clicking in the preview remains to be verified.
- Evidence — [Vacancy API integration test](../tests/test_local_vacancies.py), `.local/logs/e2-vacancies-tests.log` and `.local/logs/e2-vacancy-preview.log`.
- Follow-up — Implement candidates, application transitions, assessments, contacts and tasks and connect them to the workspace.
- Related entries — [057](./DECISIONS.md#057--keep-vacancy-criteria-immutable-and-record-vacancy-lifecycle-events)

### R063 — Candidate and application workflow verified through the local API

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E2 Build the recruiter workspace and application flow, §§ 2.1 and 9.3, implement the remaining core domain operations
- Kind — Intermediate
- Outcome — The integration test followed a synthetic candidate with two applications. One passed screening and interview, skipped an inapplicable test, recorded offer acceptance and hire, and was archived with its stage intact. The second application kept its original stage and data. The test also recorded a contact and created and closed a recruiter task.
- Verification — The test confirmed distinct histories, minimized candidate list responses, application deduplication, revision conflicts, assessment requirements, and the separate offer acceptance requirement. Migration `0003` preserves each stage event's application revision.
- Repository verification — All 104 Python tests, frontend lint and type checks, the desktop web build and Rust Clippy passed.
- Evidence — [Application workflow test](../tests/test_local_applications.py) and `.local/logs/e2-application-core-check.log`.
- Follow-up — Connect candidates, applications, stage and assessment forms, contacts and tasks to the desktop workspace.
- Related entries — [058](./DECISIONS.md#058--enforce-the-application-lifecycle-on-the-server)

### R064 — Recruiter workspace connected to the local profile

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E2 Build the recruiter workspace and application flow, §§ 9.1–9.3, connect the local workspace to the profile API
- Kind — Intermediate
- Outcome — The desktop has an overview, vacancy and candidate details, application and task lists, and forms for stages, confirmed assessments, offer decisions, contacts and notes. The integration test verified separate histories for two applications, consistent candidate and application counts, filters applied to the same application, and stale note rejection.
- Verification — All 104 Python tests, frontend formatting, lint, type checks, generated contract checks, the desktop web build and Rust Clippy passed. The native preview launched on a fresh profile in R062. Desktop click-through remains open for acceptance.
- Follow-up — Continue with E3 file import. Complete the links to the other feature screens and the cross-feature acceptance checks after those features are available. Predictions and other checks that require the trained bundle remain open.
- Evidence — [Application workflow test](../tests/test_local_applications.py), `.local/logs/e2-workspace-check.log`.
- Related entries — [059](./DECISIONS.md#059--share-recruitment-actions-across-the-workspace-and-keep-candidate-notes-versioned)

### R065 — Local file formats and bilingual scan extraction verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E3 Implement reviewed resume and vacancy imports, §§ 4.1–4.2, validate and extract supported file formats
- Kind — Intermediate
- Outcome — Verified PDF text, DOCX paragraphs and tables, Windows-1251 text, quoted semicolon CSV, and XLSX. Tesseract 5.5.4 read Russian and English text from a synthetic image-only PDF and returned confidence for that page. The parser rejected encrypted and damaged PDF files, invalid Office containers, binary text, empty files, invalid MIME and over-limit PDF page counts.
- Environment — The Tesseract wheel runs in the repository's `.venv/`. Both official language files passed the pinned checksum verification under `downloads/native/tesseract/`.
- Evidence — [Parser tests](../tests/test_import_parsers.py), all three focused checks passed.
- Follow-up — Persist private upload receipts, editable previews and atomic confirmation, and connect the native import screen.
- Related entries — [060](./DECISIONS.md#060--bound-local-parsing-and-pin-the-tesseract-language-data)

### R066 — Reviewed file import and confirmation verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E3 Implement reviewed resume and vacancy imports, §§ 4.1–4.2, complete the local upload, review and confirmation flow
- Kind — Final for E3
- Outcome — The integration test imported a valid resume in the same batch as a broken PDF, corrected the name before confirmation, verified replay and content-hash deduplication, and attached the confirmed candidate to an open vacancy. It checked the private original's permissions and exact bytes, the reviewed document fields, a duplicate row skip, a changed vacancy requirement version and removal of a discarded draft.
- Repository verification — All 108 Python tests, frontend lint and formatting, the generated API contract, the desktop build and Rust Clippy passed. The native development app launched against a clean revision `0005` profile. Native picker and save interaction remain part of desktop acceptance.
- Evidence — [Import workflow test](../tests/test_local_imports.py), `.local/logs/e3-reviewed-import-check.log` and `.local/logs/e3-native-preview.log`.
- Follow-up — Complete candidate deletion and retention under E6, and verify vacancy link import in the market integration.
- Related entries — [061](./DECISIONS.md#061--keep-import-drafts-private-and-confirm-each-selected-record-transactionally)

### R067 — Verified matching and comparison without stage predictions

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E4 Integrate local predictions and explanations, §§ 6.1 and 9.3, verify the matching workspace and saved snapshots
- Kind — Intermediate
- Outcome — The API test recorded independent criterion evidence for two applications from one candidate, counted three months across two overlapping periods, retained an unknown mandatory zero-weight criterion, rejected stale verification, filtered on current confirmed skills, and compared applications within one vacancy. Changing the weights and verification left the saved score and evidence snapshot intact.
- Text check — The pinned multilingual E5 encoder ran on the local CPU and returned 0.9383 for a synthetic pump-selection text pair. Extraction used professional fields and the original encoder receipt. This check used the previously acquired encoder.
- Repository verification — All 109 Python tests, the generated contract, frontend build and lint, and Rust Clippy passed.
- Evidence — [Local matching test](../tests/test_local_matching.py) and `.local/logs/e4-local-matching-check.log`.
- Deferred — The approved stage-specific model bundle, forecasts, calibration and forecast explanations require the owner's training results and remain open.
- Related entries — [062](./DECISIONS.md#062--version-professional-criterion-evidence-independently-of-hiring-predictions)

### R068 — Operational analytics and chart exports verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E5 Add recruitment analytics and chart exports, §§ 6.2–6.5 and 9.4, local observations, costs, reporting and file output
- Kind — Intermediate
- Outcome — The three-vacancy fixture produced 22,000 RUB across three confirmed starts, with the zero-hire vacancy included in expenses and excluded from time to fill. The test distinguished the first-contact hire duration from the fill duration, rejected a short performance window, evaluated mature retention evidence and verified that a later expense edit preserved the earlier cutoff.
- Export and rates — Verified CSV data, a PDF with Russian chart text and a PNG export. The synthetic rate case checked a 100-unit JPY nominal. The live Bank of Russia endpoint returned 43 official rates for 2025-01-15 after switching the project HTTPS client to its locked certificate bundle. Source responses are in `downloads/fx/bank-of-russia/`.
- Repository verification — All 110 Python tests, frontend type checks, formatting and build, generated API contract and Rust Clippy passed. Native click-through and desktop accessibility remain part of § 9.5 acceptance.
- Evidence — [Analytics and export test](../tests/test_local_analytics.py), `.local/logs/e5-analytics-check.log` and the [Bank of Russia rate feed documentation](https://www.cbr.ru/development/sxml/).
- Deferred — Reports that need trained model metrics remain open.
- Related entries — [063](./DECISIONS.md#063--use-dated-recruitment-facts-and-explicit-expense-coverage-for-operational-reports)

### R069 — Encrypted profile backup format and isolated recovery verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E6 Add data export backup and recovery, § 11, implement backup encryption and structural validation
- Kind — Intermediate
- Outcome — Created and restored a synthetic SQLite profile with one linked resume. The restored candidate ID and original bytes matched. Wrong passwords, changed ciphertext authentication data and changed source attachments failed validation. Cancelled work left the previous completed copy available and preserved the active profile.
- Evidence — [Portable profile backup test](../tests/test_profile_backup.py).
- Follow-up — Connect password and file selection, background work, restore activation, data export, retention and deletion through the settings workspace.
- Related entries — [064](./DECISIONS.md#064--authenticate-portable-backups-before-opening-an-isolated-restored-profile)

### R070 — Desktop storage actions and offline profile workflow verified

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E6 Add data export backup and recovery, § 11, publish the storage controls and verify the local flow
- Kind — Final for E6
- Outcome — Exported a selected candidate and exact original with a mapping and checksum manifest, downloaded and reuploaded an encrypted copy, validated a new profile, and selected it explicitly while the original profile remained available. The deletion flow required archive and name confirmation, removed the selected original and invalidated its export. The unrelated candidate and previously created backup were still available.
- Verification — The workflow ran against the local API without external services. All 112 Python tests, frontend type checks and build, generated contract and Rust Clippy passed. Native file chooser and profile restart click-through remain in desktop acceptance.
- Evidence — [Storage workflow test](../tests/test_storage_workflows.py) · [Portable backup tests](../tests/test_profile_backup.py), `.local/logs/e6-storage-check.log`.
- Related entries — [065](./DECISIONS.md#065--separate-backup-validation-profile-activation-and-personal-data-erasure)

### R071 — Public provider contracts and local Horilla API checked

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F1 Pin external service contracts and fixtures, §§ 7.6 and 10.1–10.3, source review and dated probes
- Kind — Final for F1
- HeadHunter — A public search for engineering plumbing in Saint Petersburg returned HTTP 403 with a forbidden result on this Mac. Work on validation, filtering and cached snapshots can proceed using the documented public schema and synthetic fixtures. The probe response is in the ignored `downloads/integrations/hh/` folder.
- Horilla — Downloaded and verified release 2.5.0, revision `df40aa19035f2ced2b136be5d32ce0526496f0d7`. The local SQLite migrations completed. Loopback readiness, JWT login, companies, positions, recruitment and candidate lists returned 200. A dated recruitment returned 201. A candidate without a PDF returned 400, with a synthetic PDF returned 201, and its stage update via PUT returned 200. An undated recruitment returned 500 after creating the record, which the subsequent read confirmed.
- Cloudflare — Verified the official Workers AI request and Gateway logging contracts. No request with recruitment data was sent. Live explanations remain dependent on a model and configured credentials.
- Evidence — [HeadHunter synthetic response](../tests/fixtures/integrations/hh_public.json) · [Horilla contract fixture](../tests/fixtures/integrations/horilla_2_5_0.json) · [Local Horilla launcher](../scripts/horilla_local.sh).
- Related entries — [066](./DECISIONS.md#066--pin-horilla-250-and-constrain-external-requests-to-verified-contracts)

### R072 — Public market capture and comparison verified with recorded contract shapes

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F2 Integrate hh.ru vacancy search, §§ 10.1–10.2, desktop search, saved snapshots, comparison and review
- Outcome — The synthetic provider test verified two-page capture and deduplication, current request parameters, script removal from public HTML, optional schedules, comparison with an internal skill synonym, the small-sample salary gate, and editable vacancy import with the source link. A forbidden search and a CAPTCHA detail response preserved the previous snapshot. The native link command rejects non-vacancy routes, foreign hosts and arbitrary ports.
- Live checkpoint — The direct public request returned HTTP 403 on this Mac. F2 remains open for a successful live search and detail request through the desktop flow.
- Evidence — [Market workflow test](../tests/test_market_integration.py) and `.local/logs/f2-market-check.log`.
- Related entries — [067](./DECISIONS.md#067--save-dated-public-market-samples-and-review-selected-listings-before-import).

### R073 — Keychain settings and explicit integration diagnostics implemented

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3 and F4, §§ 7.6 and 10.3, credential settings and connectivity diagnostics
- Outcome — Added macOS Keychain controls for both services. The isolated local API test verified no outbound request from settings changes, rejection on a missing credential or mismatched destination, the exact Cloudflare headers and synthetic diagnostic, the Horilla directory probe, and absence of the generated token in database files and responses.
- Remaining checks — The native login Keychain round trip is part of local acceptance. Cloudflare gateway settings, live credentials and all forecast-related work remain open. No live Cloudflare request was sent.
- Evidence — [Synthetic connection checks](../tests/test_integration_connections.py) and `.local/logs/f3-credentials-check.log`.
- Related entries — [068](./DECISIONS.md#068--keep-integration-credentials-in-the-profile-bound-macos-keychain-entry).

### R074 — Horilla 2.5.0 selective export verified against the local server

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F4 Add the optional Horilla export adapter, § 10.3, preview, partial export, confirmed PDF, repeat and file fallback
- Kind — Final for the independent F4 workflow
- Outcome — The loopback server accepted a synthetic unpublished vacancy and a single candidate/application after separate PDF consent. A second export reused the remote ID and updated the stage to interview. A local change invalidated the old preview. The server left the synthetic candidate's gender unset. With the endpoint disconnected, the same selection produced a CSV package.
- Coverage — The synthetic contract test simulated HTTP 500 after server writes and verified reconciliation to the stored vacancy and application. Current supported stages are new, screening, assessment, interview, hired and rejected. Offer and withdrawal, requirement details, historical events, notes and optional record groups use the existing file export. The schema advanced to 0008 for destination-scoped mappings.
- Deferred — Forecast output and forecast-specific acceptance remain dependent on model results.
- Evidence — [Integration test](../tests/test_horilla_export.py), `.local/logs/f4-horilla-live-check.log` and `.local/logs/f4-horilla-check.log`.
- Related entries — [069](./DECISIONS.md#069--map-a-reviewed-local-export-to-private-horilla-recruitment-records).

### R075 — Profile persistence and selected backup removal verified

- Date and phase — 2026-12-12, phase G
- Step and plan reference — G1 Verify profile storage and retention, §§ 8 and 11, persistence and removal
- Outcome — Verified profile reopen, exclusive ownership, deletion of a confirmed original, export invalidation and availability of an unrelated candidate. The matching service computes live vectors in process memory. Durable criterion evidence and matching results are local SQLite records. Uploaded drafts, confirmed originals, reports, backups and migration recovery files use scoped profile directories. Development tool caches and logs stay under `.local`.
- Removal check — SQLite reported secure deletion enabled. An unconfirmed request preserved the test backup. An explicitly confirmed request removed the selected file, including on a replay, while the restored profile and separately saved copy remained available.
- Evidence — [Profile lifecycle test](../tests/test_local_profile.py), [storage workflow test](../tests/test_storage_workflows.py) and `.local/logs/g1-storage-check.log`.
- Related entries — [070](./DECISIONS.md#070--make-profile-backup-removal-explicit-and-limited-to-one-managed-copy).

### R076 — Credential and outbound request boundaries verified

- Date and phase — 2026-12-12, phase G
- Step and plan reference — G2 Verify secrets and network boundaries, §§ 7.6, 8, 10 and 11, credential handling and outbound policy
- Outcome — The native macOS Keychain test wrote, read and removed one synthetic item and rejected the same entry for another destination. Local API checks rejected an unauthenticated request, a browser Origin header, an oversized body and a mismatched integration target. HTTP connector tests verified direct transport regardless of proxy environment variables, rejection of redirects and a response-size cap. Integration tests verified that credentials never appeared in saved settings, job responses or the SQLite fixture.
- Live scope — Horilla was verified on loopback with a synthetic fixture. The direct hh.ru probe remained blocked by HTTP 403. Cloudflare diagnostics used a synthetic provider response with exact gateway headers. No real gateway credentials or forecast data were used.
- Evidence — [Transport test](../tests/test_integration_http.py), [connection tests](../tests/test_integration_connections.py), `.local/logs/g2-network-check.log` and `.local/logs/g2-keychain-check.log`.
- Related entries — [068](./DECISIONS.md#068--keep-integration-credentials-in-the-profile-bound-macos-keychain-entry).

### R077 — Failed upgrades leave the original profile intact

- Date and phase — 2026-12-12, phase G
- Step and plan reference — G3 Verify interrupted operations and recovery, §§ 11–13, interrupted migration, retries and verified restore
- Outcome — A test upgraded a private copy of schema 0007, removed the synthetic row from that copy and injected an interruption. The original database was byte-for-byte identical, and its recovery snapshot was retained. A successful retry published schema 0008 and preserved the row. Valid, corrupted, wrong-password and interrupted backup paths were checked alongside durable job recovery.
- Evidence — [Migration failure test](../tests/test_local_profile.py), [profile backup test](../tests/test_profile_backup.py), [durable jobs test](../tests/test_local_jobs.py) and `.local/logs/g3-recovery-check.log`.
- Related entries — [071](./DECISIONS.md#071--verify-profile-migrations-on-a-copy-before-replacing-the-database).

### R078 — Production shell and synthetic acceptance inputs verified

- Date and phase — 2026-12-12, phase H
- Step and plan reference — H1 Add full-system acceptance fixtures, §§ 12.1–12.3, release shell, profile bootstrap and fixture verification
- Outcome — All 118 Python tests and project checks for the frontend, contracts and Rust passed before starting the release shell. The synthetic Russian scan returned OCR confidence 94, equivalent-skill DOCX and term-only TXT opened as text, and the malformed PDF was rejected. Tauri built the optimized arm64 shell and the local window bundle. Launching with a clean acceptance profile started the local API and reached ready.
- Scope — Native window inspection timed out at the UI tool. Interactive click-through and full model-based acceptance remain open. The shell used the project API launcher during this phase.
- Evidence — [Acceptance matrix](../reports/acceptance/independent-v1.json), `.local/logs/h1-suite.log`, `.local/logs/h1-production-build-fixed.log`, `.local/logs/h1-input-check.log` and `.local/logs/h1-bundle-window.log`.
- Related entries — [072](./DECISIONS.md#072--isolate-production-acceptance-inputs-and-preserve-loadable-release-build-tools).

### R079 — Filtered lists and exact task exports verified

- Date and phase — 2026-12-12, phase H
- Step and plan reference — H3 Fix independent acceptance gaps, §§ 9.1, 9.5 and 12.3, search, ordering, confirmed bulk actions and filtered CSV
- Outcome — The vacancy, candidate, application and task screens offer confirmed actions on selected rows and an export of the applied filter. Application text search covers a candidate name and linked vacancy title. Task search is case-insensitive, the cursor includes the active sort and query, and the export fixture contained only the explicitly selected task.
- Verification — All 118 Python tests, TypeScript production build, generated API contract and Rust checks passed. Native keyboard and resize acceptance remain open.
- Evidence — [Matching and search test](../tests/test_local_matching.py), [selected task export test](../tests/test_storage_workflows.py) and `.local/logs/h3-filtered-lists-check.log`.
- Related entries — [073](./DECISIONS.md#073--reuse-record-operations-for-confirmed-list-actions-and-filtered-exports).

### R080 — Idle job polling verified during an independent write transaction

- Date and phase — 2026-12-12, phases H and I
- Step and plan reference — H3 and I2, § 8.2, package integration follow-up
- Outcome — The empty queue now returns without a write reservation while a separate connection holds a SQLite write transaction. Recovery, cancellation, profile migrations and matching continued to pass the eight focused checks.
- Evidence — [Local job test](../tests/test_local_jobs.py) and `.local/logs/i2-idle-jobs-check.log`.
- Related entries — [074](./DECISIONS.md#074--avoid-acquiring-a-sqlite-write-reservation-while-the-job-queue-is-empty).

### R081 — Standalone arm64 acceptance package assembled with local resources

- Date and phase — 2026-12-12, phase I
- Step and plan reference — I1 Package the standalone arm64 app, § 13, local signature and frozen resources
- Outcome — Produced an arm64 Tauri application bundle with an arm64 frozen API, OCR language packs, SQLite migrations, versioned metric data and the existing pinned E5 encoder. The bundle passes strict local code-signature verification and has an inventory with checksums. Early acceptance builds exposed missing metric YAML and a Transformers dependency-data file, which the package recipe now includes. A frozen resource tracker warning was addressed in the bootstrap.
- Scope — The acceptance output is labeled separately under `dist/acceptance/`. The full model-enabled release remains open.
- Evidence — [Packing script](../scripts/build_macos.sh), [resource manifest implementation](../scripts/bundle_manifest.py) and `.local/logs/i1-arm64-build-v5.log`.
- Related entries — [075](./DECISIONS.md#075--package-the-independent-application-in-a-versioned-local-acceptance-bundle).

### R082 — Packaging invocation consolidated after the interrupted repeat build

- Date and phase — 2026-12-12, phase I
- Step and plan reference — I1 Package the standalone arm64 app, § 13, repeatability of the package recipe
- Outcome — The v4 recipe invoked PyInstaller repeatedly with different resource lists. The build was stopped and its workspace retained. The replacement uses one argument array with all required data and a project-only Python module search path. The earlier acceptance bundles remain in their own directories.
- Evidence — [Packaging arguments](../scripts/build_macos.sh), `.local/logs/i1-arm64-build-v4.log` and `.local/logs/i1-arm64-build-v5.log`.
- Related entries — [075](./DECISIONS.md#075--package-the-independent-application-in-a-versioned-local-acceptance-bundle).

### R083 — Arm64 acceptance bundle passed the independent frozen workflow

- Date and phase — 2026-12-12, phase I
- Step and plan reference — I2–I4, §§ 12.3 and 13, fresh profile, upgrade, recovery and file inventory
- Build — PRISM-AI 0.1.0, arm64, source commit `8f5fc4f`, database revision 0008, local ad hoc signature. The package is `dist/acceptance/arm64-independent-v5/PRISM-AI.app` and its local `manifest.json` inventories 7,767 resources.
- Fresh profile — The actual frozen API bound to loopback, rejected a request without the session, imported a synthetic PDF scan with OCR confidence 94, and computed E5 text similarity 0.9283. Export, encrypted backup, separate restore, explicit activation and reopen all succeeded. The original document bytes matched after reopen.
- Upgrade and rollback — The frozen service upgraded a copy of schema 0007 to 0008 with the saved settings and document intact. It rejected an unknown future schema and kept that database byte-for-byte unchanged. The preserved migration snapshot booted successfully on a separate rollback profile with the expected settings and attachment.
- Native process — Launching the packaged desktop with a minimal macOS environment started a private child, acquired the test profile lock and released it after the desktop exited. Recomputing the file inventory after the checks confirmed that the bundle resources had the same hashes. The package contained no source dataset or profile database.
- Project checks — All 119 Python tests and frontend, contract, Rust and secret checks passed. Horilla continued to return readiness HTTP 200 on loopback. No active training process was found and prior experiment directories remained in place.
- Remaining acceptance — Interactive desktop accessibility and click-through were unavailable because the interface tool timed out. Live HeadHunter access returned HTTP 403. Forecasts, model metrics, forecast explanations, the model-enabled release and phase J remain outside this work.
- Evidence — [Packaged verification](../scripts/verify_macos_bundle.py), `.local/logs/i1-arm64-build-v5.log`, `.local/logs/i2-frozen-v5.log`, `.local/logs/i2-frozen-v5-service.log` and `.local/logs/i4-final-project-check.log`.
- Related entries — [075](./DECISIONS.md#075--package-the-independent-application-in-a-versioned-local-acceptance-bundle) and [076](./DECISIONS.md#076--verify-the-frozen-service-and-profile-recovery-under-a-finder-like-environment).

### R084 — Integration diagnostics and local training prerequisites rechecked

- Date and phase — 2026-12-12, phases D and F
- Step and plan reference — D3 readiness only, F2, F3 and F4, local runtime, provider access and diagnostics
- Outcome — The Cloudflare fixture accepts the expected JSON response and rejects text, extra fields and an explicit cache hit. It reports HTTP 429 separately. The live Cloudflare check remains pending an owner-configured Gateway and credential. The restarted local Horilla returned HTTP 200 and passed the optional live synthetic export test. The repeated public HeadHunter search returned HTTP 403.
- Training readiness — The stage-data and E5 vector cache manifests were present. The retained study directories contained 79 classical and 39 neural run manifests. The native arm64 Python environment had MPS available outside the sandbox. Training and final test evaluation were left for the owner.
- Evidence — [Connection diagnostics test](../tests/test_integration_connections.py), `.local/logs/horilla-integration-recheck.log` and `downloads/integrations/hh/public-search-2026-12-12-followup.json`.
- Related entries — [077](./DECISIONS.md#077--require-structured-synthetic-output-from-the-cloudflare-connection-check).

### R085 — Cloudflare connection setup verified with explanations disabled

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, settings, Keychain entry and a standalone diagnostic
- Outcome — Added settings guidance for Account ID, Gateway ID and the Keychain token. The synthetic endpoint test confirmed that an explicit diagnostic succeeds with explanations disabled and leaves that setting unchanged. Verified that the tested `.env` and `.env.local` paths are ignored and untracked.
- Scope — The changes are in the source workspace. The existing macOS acceptance bundle remains the previous build. Live Cloudflare access still requires the owner's account and gateway setup.
- Evidence — [Settings screen](../apps/desktop/src/Settings.tsx), [connection test](../tests/test_integration_connections.py) and `.local/logs/cloudflare-setup-check.log`.
- Related entries — [078](./DECISIONS.md#078--allow-manual-cloudflare-diagnostics-with-explanations-disabled).

### R086 — Local Cloudflare file import verified

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, editable settings and explicit credential import
- Outcome — The settings form stays mounted after a save. Credential fields accept drafts before the destination is set and retain the token when a save fails. Account and gateway values are visible in the settings form.
- Verification — The native development application imported a synthetic credential into macOS Keychain in a separate profile. The SQLite check found the expected account and default gateway, preserved the explanation setting and found no copy of the synthetic token. Rust checks cover malformed values, duplicate keys and private file permissions. The full project check passed 119 Python tests, frontend checks, contract generation, Rust lint and the secret scan.
- Evidence — [Native import and regression tests](../apps/desktop/src-tauri/src/cloudflare_env.rs) and `.local/logs/cloudflare-env-project-check.log`.
- Related entries — [079](./DECISIONS.md#079--keep-integration-drafts-mounted-and-import-a-private-cloudflare-settings-file).

### R087 — Desktop integration permissions aligned with the command dispatcher

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F2–F4, §§ 7.6 and 10.1–10.3, native integration controls
- Finding — In the native window, the draft token survived saving the destination and a failed credential write. The command manifest and main-window capability lacked the permissions for the provider actions registered by the dispatcher.
- Outcome — Added the eight missing app commands and their corresponding main-window permissions. The new contract check reproduced the mismatch after commit `c0ee82b` and passed with both lists corrected.
- Native verification — In a fresh development profile, entered a synthetic token before saving Account ID and Gateway ID. The draft survived the settings save, Keychain accepted the token, and the input cleared after success. A subsequent invalid token left the existing Keychain entry and the new draft available while the window showed the validation error.
- Project checks — All 120 Python tests and the frontend, contract, Rust lint and secret checks passed. The five default Rust unit tests passed as well.
- Evidence — [Dispatcher permission contract](../tests/test_api_contract.py), [main window capability](../apps/desktop/src-tauri/capabilities/default.json) and [080](./DECISIONS.md#080--declare-the-native-integration-commands-for-the-main-window).

### R088 — Signed arm64 app verified with Cloudflare file import

- Date and phase — 2026-12-12, phases F and I
- Step and plan reference — F3 and I1–I2, §§ 7.6 and 13, bundle refresh and native import
- Build — `dist/acceptance/arm64-independent-v7/PRISM-AI.app` contains the desktop source from `e5c96a9` and the matching frozen service. The local signature passed strict verification and the manifest covers 7,767 resources.
- Verification — The signed application imported a synthetic `.env.local` credential into Keychain using an isolated packaged profile. SQLite contained the account and default gateway, and the credential was absent from the database and local launch log. The frozen workflow verified private loopback startup, OCR, E5 matching, backup, restore, schema upgrade, native child lifetime and unchanged bundle resources.
- Follow-up — A live Cloudflare response requires the owner's token and chosen gateway. The standalone acceptance bundle covers workflows independent of the D6 forecast models.
- Evidence — `.local/logs/cloudflare-arm64-v7-build.log`, `.local/logs/cloudflare-arm64-v7-import.log`, [frozen workflow verifier](../scripts/verify_macos_bundle.py) and [081](./DECISIONS.md#081--refresh-the-local-acceptance-app-after-the-desktop-permission-fix).

### R089 — Cloudflare model preference and probe routing verified

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, model preference and synthetic connection check
- Outcome — The model dropdown defaults to Google Gemma 4 26B A4B. The profile API persists a supported model and rejects unsupported IDs. The connection check uses the saved model and reports which model was tested.
- Verification — All 120 Python tests and the frontend, contract, Rust lint and secret checks passed. The mocked gateway verified the default for a fresh profile and for saved settings without a model, a subsequent Llama choice, the reset to Gemma and the model-specific request parameters. The native development window showed Gemma preselected and Llama in the dropdown. The accessibility tool timed out on the selection action, and persistence was verified directly through the packaged API.
- Build — `dist/acceptance/arm64-independent-v8/PRISM-AI.app` contains source from `5f470d6`. Its packaged API returned Gemma by default, retained a saved Llama choice after restart and supported resetting to Gemma. The local signature and frozen acceptance workflow passed, including OCR, E5 matching, recovery and native service startup.
- Evidence — [Connection regression test](../tests/test_integration_connections.py), [profile settings](../services/api/settings.py), `.local/logs/cloudflare-model-project-check.log`, `.local/logs/cloudflare-arm64-v8-model-check.log`, `.local/logs/cloudflare-arm64-v8-acceptance.log` and [082](./DECISIONS.md#082--default-the-selectable-cloudflare-model-to-gemma-4).

### R090 — Clean D3 retraining prepared without starting a fit

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3, §§ 7.1–7.2, training run preparation
- Outcome — Moved 60 prior run paths into `.local/model-archive/before-fresh-v1/` and confirmed the active D3 directory contained only the stage matrices, fixed E5 embeddings and encoder receipt. The release provides 140,000 train and 15,000 validation selection applications before stage eligibility filtering.
- Verification — The non-fitting check verified the development file hashes, pinned encoder, and Apple Metal and listed the 12 steps. The new run path is `.local/d3/training-runs/fresh-v1/`. The owner starts the training queue.
- Evidence — [Training launcher](../scripts/train.sh), `.local/model-archive/before-fresh-v1/relocated.json` and [083](./DECISIONS.md#083--start-a-clean-d3-comparison-through-one-local-command).

### R091 — Training dashboard and run summary verified with fixtures

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3, §§ 7.1–7.2, training progress and final run files
- Outcome — `./scripts/train.sh` opens a live dashboard for the default `fresh-v1` run and prevents idle sleep for the lifetime of the launcher. The dashboard separates elapsed active time from wall time and shows progress by model family and stage. The run writes raw logs, individual task states, and a Markdown and JSON summary with artifact links, model parameters, validation metrics and wall times.
- Verification — The no-fit preflight verified the prepared matrices, E5 inputs and Metal and found 9 auxiliary tasks, 100 classical studies and 100 neural runs. The subprocess fixtures checked updates during quiet periods, evidence-based ETA, interruption and restart state, and the final summary contents. No real training run was started.
- Evidence — [Non-fitting checks](../tests/test_training_progress.py), [Progress dashboard](../ml/training/progress.py) and [084](./DECISIONS.md#084--track-the-exact-training-queue-in-a-live-terminal-dashboard).

### R092 — Full D3 comparison completed and verified

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D3, § 7.2, full model comparison and weight sensitivity
- Kind — Final
- Action — Verified the owner-run `fresh-v1` comparison against the frozen protocol on synthetic v1 train and validation selection. Rechecked the experiment inventory, report checksums and training log.
- Outcome — 209 of 209 tasks completed in 11 h 19 min 41 s, including 100 classical studies with 30 trials and five seed refits each, and 100 neural fits. All 959 report files matched their recorded checksums. The report provides per-seed and role-family metrics, paired stage comparisons, and quality-weight sensitivity. Mean potential Q MAE for MTL ranged from 0.1415 to 0.1647 across the five stages. The observed Q branch trailed simple baselines. No survival cohort met the event minimum. Final test data remained closed.
- Evidence — `.local/d3/training-runs/fresh-v1/summary.md`, `report/index.md`, `report/inventory.json`, `report/manifest.json` and `stage-comparison/manifest.json` within that run.
- Follow-up — Start D4 model selection and calibration. Preserve the sealed test split until the candidate and its acceptance criteria are frozen.
- Related entries — R090, R091.

### R093 — Preliminary calibration exposed an overly strict display rule

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D4, §§ 7.2–7.4, preliminary calibration and missing input handling
- Kind — Intermediate
- Outcome — The initial sandboxed MPS invocation could not access Metal. A local Metal invocation completed the preliminary calibration. Requiring a complete match score left only 5,321 of 15,000 match-stage calibration rows eligible even though the stage checkpoint and partial evidence were confirmed. The exploratory candidate also used the lowest-MAE seed by checkpoint.
- Evidence — `.local/d4/candidate-v1/manifest.json`, `.local/d4/candidate-v1-charts/`.
- Follow-up — Keep the exploratory artifact for comparison. Repeat on the same development calibration fold with the predetermined seed and explicit support for partial evidence.
- Related entries — R092, 085.

### R094 — Five-stage release candidate calibrated and frozen

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D4, §§ 7.2–7.4, fixed weights, probability calibration, uncertainty and local Shapley explanations
- Kind — Final
- Outcome — Reused the five stage weights for seed 20261030. Calibrated A and R12 on the dedicated validation calibration fold. Eligibility was 14,997/15,000 for match, 14,266/14,269 for screening, 3,487/3,488 for assessment, 2,636/2,636 for interview and 1,021/1,021 for offer. Calibration-set ECE was at most 0.01167. The five Q interval radii, in stage order, were 0.31085, 0.31158, 0.28145, 0.27002 and 0.25890. Local contribution checks reconstructed the calibrated Q. Only aggregated importance, contribution distributions and dependence summaries were saved in the report.
- Evidence — `python -m ml calibrate --version candidate-v2`, `.local/d4/candidate-v2/manifest.json` (SHA-256 `4faecec02135e7fd8378e4c55c95d27cd39d3568a0994df6423520bbe38778ec`), `.local/d4/candidate-v2-charts/`. Inference regression tests cover partial evidence, missing professional facts, unknown roles and explanation reconstruction.
- Follow-up — Complete export parity and run the sealed final evaluation once for this candidate on D5.
- Related entries — R092, R093, 085.

### R095 — Frozen model exports replayed in a separate process

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D5, §§ 7.4–7.5, export and replay before opening test
- Kind — Intermediate
- Outcome — The exploratory variable-batch TorchScript trace failed replay, and PyTorch rejected a later dynamic export. Fixed batches of 32 worked for all five stages. Replayed the original D3 outputs and separately checked one-row and 32-row exported predictions. The largest separate-process absolute difference was 1.1921e-7 against a 1e-5 tolerance. The existing Python test suite passed 123 tests and the three new inference regression tests passed independently.
- Evidence — `.local/d5/candidate-v2/bundle/replay.json`, `.local/d5/candidate-v2/bundle/manifest.json` (SHA-256 `46106733a84e38ae21b0dfe4a1a6fe0c42c5d6afdadb6dd005aeede30ad9f8d8`), `python -m ml replay-model .local/d5/candidate-v2/bundle`.
- Follow-up — Open the final evaluation once with the frozen candidate and release thresholds.
- Related entries — R094, 086.

### R096 — Desktop checks and public market endpoint rechecked

- Date and phase — 2026-12-13, phases F and H
- Step and plan reference — F2, §§ 10.1–10.2, live public search; H1, § 12.1, independent build and static checks
- Kind — Intermediate
- Outcome — The four existing market, connection and integration HTTP tests passed. A bounded request to the documented hh.ru public vacancy search returned HTTP 403 with the provider error type `forbidden`. A live successful search, detail and comparison remain open under F2. The full project check passed 126 Python tests, desktop lint and formatting, OpenAPI type consistency, the Vite production build, Cargo formatting and Clippy, and the repository secret scan.
- Evidence — `bash scripts/check.sh`, `.local/logs/f2-public-probe-20261213.json`.
- Follow-up — Run full system acceptance with the approved model once it is available.
- Related entries — R072, R083.

### R097 — Cloudflare explanation packet and local fallback verified on a fixture

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F3, § 7.6, typed JSON explanation, evidence references and privacy-minimized request
- Kind — Intermediate
- Outcome — The synthetic fixture verified rounding and field selection, JSON Mode, non-streaming, payload logging and cache request controls, and fallback to local text when the response cited an unknown fact. The synthetic private fields were excluded from the request. The test made no external call.
- Evidence — `tests/test_cloudflare_explanation.py`, `services/api/integrations/explanations.py`, official Cloudflare Workers AI JSON Mode and AI Gateway REST references in § 7.6.
- Follow-up — Connect the provider to confirmed predictions after the user preview and verify the configured gateway in the native application. The F3 checklist remains open.
- Related entries — 087, R073.

### R098 — Model registration and runtime guard prepared

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D6, § 7.5, checked local registry and release interface
- Kind — Intermediate
- Outcome — Added a registration command, a rollback selector and a stage predictor that accepts confirmed snapshots from the shared feature contract. Registration rejects a candidate with failed gates. The rejection regression passed and created no registry entry. Inference also checks the approved encoder and reconstructs local explanations against the exported Q. No release version was activated during this check.
- Evidence — `python -m ml register-model --help`, `ml/inference/predictor.py`, `tests/test_release_inference.py`.
- Follow-up — Register only after D5 passes. The D6 checklist remains open.
- Related entries — 088, R095.

### R099 — Sealed final evaluation passed all numerical release gates

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D5, §§ 7.4–7.5, one frozen final test run
- Kind — Final
- Outcome — The exported candidate passed application error and baseline tolerances, binary calibration, coverage, ranking, and vacancy cost and time gates at all five checkpoints. Q MAE was 0.1428–0.1659. Prediction coverage exceeded 99.9% and observed Q interval coverage was 89.7–90.3%. A and R12 ECE stayed below 0.019. All 1,200 controlled age pairs produced an identical professional text projection and all stage counterfactual checks passed. Paired stage estimates and bootstrap intervals were recorded for all five outcomes.
- Limitations — The calibrated outcomes and reported intervals apply to the synthetic data protocol. The control changes an explicit age line only. It does not substantiate parity by other characteristics, by proxy, or on real hires. The open [FairJob benchmark](https://huggingface.co/datasets/criteo/FairJob) measures advertising behavior without the longitudinal component labels and five confirmed checkpoints used here. It was not substituted as a matched final evaluation. The public pipeline edge cases remain part of product acceptance.
- Evidence — `.local/d5/candidate-v2/test-opening.json`, `final-evaluation.json` (SHA-256 `f7ef9074e66a067ea2ef42a063cc1d000a774ff2ba8995c18b688f782403a9eb`), `bundle/replay.json` and `charts/` within the same run.
- Follow-up — Register the approved local model and connect it to the application. Preserve the frozen test report.
- Related entries — R094, R095, R098.

### R100 — Approved model registered and replayed locally

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D6, § 7.5, local registry, manifest, model card and inference
- Kind — Final
- Outcome — Registered `candidate-v2` and activated the local release link. Checked the required model, preprocessing, evaluation and model card digests. An independent replay passed for every stage. A separate local smoke produced valid numerical predictions and reconstructing explanations from synthetic confirmed checkpoints at all five stages.
- Evidence — [Model card](../ml/artifacts/candidate-v2/MODEL_CARD.md), [manifest](../ml/artifacts/candidate-v2/manifest.json) (SHA-256 `36725cb182634996f95686f6f16066df560a3ef3b019a6d5394a37ecc331dc31`), `python -m ml replay-model ml/artifacts/approved`.
- Follow-up — Connect the registered model to the local application checks under E4.
- Related entries — R098, R099.

### R101 — Registered model connected to local application forecasts

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E4, §§ 7–9, local background forecast, uncertainty, attribution and versioned replay
- Kind — Final
- Outcome — The desktop card starts an asynchronous local prediction and displays its stage, model version, Q range, component probabilities and local contributions. The settings page exposes the installed bundle and aggregate test metrics. The API validates the saved checkpoint token, preserves forecasts after reopening the profile, and distinguishes missing evidence from an unsupported role or unavailable model. Two end-to-end API variants passed, including one using the actual approved model and local text encoder. The tests verified confirmation, persistence, stale tokens, a skipped assessment checkpoint, interview evidence and the offer checkpoint. The TypeScript and production build checks passed.
- Evidence — `tests/test_local_forecast.py`, `services/api/forecast_inputs.py`, `apps/desktop/src/Forecast.tsx`.
- Follow-up — Run native acceptance and complete the separately approved Cloudflare explanation workflow. Forecasts remain synthetic-model estimates and do not take hiring actions.
- Related entries — R067, R099, R100, 089.

### R102 — Explicit Cloudflare preview and native confirmation wired to stored forecasts

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F3, § 7.6, verified gateway preference, preview, explicit confirmation and local fallback
- Kind — Intermediate
- Outcome — The API and desktop use a saved, reduced packet scoped to an immutable forecast. Integration tests rejected an unverified gateway and declined preview without sending a request, verified the synthetic privacy acknowledgment and successful explanation, and replayed a duplicate confirmation without a second provider request. Invalid evidence references were rejected. The native command uses Keychain and does not change forecast values.
- Remaining live check — The standard local configuration does not contain a populated Account ID and API token pair. No live forecast was sent. Final gateway settings and live explanation verification remain open under F3.
- Evidence — `tests/test_local_forecast.py`, `tests/test_cloudflare_explanation.py`, `apps/desktop/src/ForecastCloud.tsx`.
- Related entries — 087, 090, R097, R101.

### R103 — Approved test metrics available in analytics and exports

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E5, §§ 6 and 9.4–9.5, synthetic evaluation filters and chart exports
- Kind — Final
- Outcome — The analytics view exposes the registered model's held-out metrics by stage and by supported role family. The synthetic source and version are distinguished from profile observations. An unrelated vacancy, applicant source, seniority or model version cannot be presented as that same held-out cohort. Export metadata includes the dataset and origin. The model analytics integration and existing local analytics tests passed.
- Evidence — `tests/test_local_forecast.py`, `tests/test_local_analytics.py`, `services/api/chart_export.py`.
- Related entries — R068, R099, R101.

### R104 — Release candidate automated checks passed

- Date and phase — 2026-12-13, phase H
- Step and plan reference — H1, § 12.1, clean synthetic fixture and all automated checks
- Kind — Final
- Outcome — The first whole-project check detected a missing idempotency contract on the cloud explanation request. The correction added request replay and a regression check. The updated project check passed all 130 Python tests, frontend lint and formatting, TypeScript contract generation and production build, Rust formatting and Clippy, and the repository secret scan. The fixture set includes a scanned PDF, equivalent-skill DOCX, term-only text and damaged PDF.
- Evidence — `.local/logs/h1-full-check-20261213.log`, [fixture inventory](../reports/acceptance/independent-v1.json), and the focused analytics and forecast checks.
- Follow-up — Complete the independent native checks. Preserve the open live-provider checks under H2.
- Related entries — R096, R101, R102, R103.

### R105 — Signed arm64 app built with the approved model

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I1, § 13, full release packaging and immutable resource inventory
- Kind — Final
- Outcome — `bash scripts/build_macos.sh --release prism-v1-local` produced the arm64 native shell and the frozen API with the approved model, its five stage graphs, local tokenizer and encoder, and OCR packs. The local ad hoc signature verified. The resource manifest inventories 7,788 files, includes the checked model and evaluated bundle hashes, and includes no local credentials, SQLite profile, or training tables. The active app link resolves to the versioned release.
- Native checkpoint — The first launched frozen service produced real offline forecasts and explanations at matching and interview. Its verification script reached chart downloads, where the CSV check rejected the intentional UTF-8 BOM. The verification now accepts that marker and a clean-profile rerun is in progress. The package was not changed to work around a test expectation.
- Evidence — `dist/releases/prism-v1-local/manifest.json`, `dist/PRISM-AI.app` and `.local/logs/model-native-v1-service.log`.
- Follow-up — Record the independent native restart, migration and recovery checks under I2–I4. Live hh.ru and Cloudflare remain separate from local checks.
- Related entries — 091, R100, R104.

### R106 — Standalone app passed local forecast and profile workflows

- Date and phase — 2026-12-13, phases E, H and I
- Step and plan reference — E2, H2, I2, §§ 9 and 12–13, standalone clean-profile workflow
- Kind — Final for E2 and intermediate for H2 and I2
- Outcome — The fresh frozen service accepted the corrected OCR fixture at confidence 94, computed E5 text similarity 0.9283, and ran approved offline forecasts with local explanations at matching and interview. The same person had a second application with independent state. CSV, PDF and PNG analytics exports succeeded after the test accepted the intended UTF-8 BOM. Encrypted backup, separate restore, activation, reopen and document byte comparison succeeded. The restored profile retained both applications and the saved forecast. The native shell started its packaged child and released the profile lock on exit. The immutable app inventory remained byte-for-byte unchanged.
- Remaining checks — F2 is waiting on a successful public hh.ru connection after repeated HTTP 403. F3 needs populated credentials and confirmed live gateway settings. Full live acceptance under H2 and I2 and the corresponding H3 sign-off remain open. The native test covers the independent local workflow and does not certify the unrun manual UI or external provider paths.
- Evidence — `scripts/verify_macos_bundle.py`, `.local/profiles/acceptance-model-native-v2/`, `.local/logs/model-native-v2-service.log`; existing application, vacancy, contact and task tests in `tests/test_local_applications.py` and `tests/test_local_vacancies.py`.
- Related entries — R064, R104, R105.

### R107 — LaunchServices and isolated installation lifecycle verified

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I2 and I3, § 13, local launch, update, recovery and app removal from its launch location
- Kind — Final for I3 and intermediate for I2
- Outcome — LaunchServices opened a locally signed copy with a separate empty profile. Moving that test app out of its launch location preserved the database byte-for-byte and left the active app unchanged. The native acceptance script upgraded a previous-schema copy, verified the document and profile, reproduced refusal of an unknown future schema, and reopened the known-good database after recovery. Neither test modified the owner's profile.
- Evidence — `.local/acceptance/model-finder-v1/verification.json`, `.local/profiles/acceptance-model-native-v2-upgrade/`, `.local/profiles/acceptance-model-native-v2-rollback/`.
- Follow-up — Retain the local app for use. The final network-integrated I2 check remains open.
- Related entries — R083, R105, R106.

### R108 — Verified local release recorded with live checks open

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I4, § 13, version, manifest, repeatable assembly and rollback
- Kind — Final
- Outcome — Recorded the locally verified `prism-v1-local` app, its resource manifest, source revision and approved model checksums. The installed predictor matches the candidate evaluated on the sealed test. The final project check passed 130 Python tests, frontend and Rust checks, contract generation, and the repository secret scan.
- Build and rollback — Build a new named version with `bash scripts/build_macos.sh --release RUN_ID`. Each build keeps its own bundle and manifest in `dist/releases/RUN_ID/`. After verifying the prior bundle's manifest and local signature, a rollback can repoint `dist/PRISM-AI.app` to that retained version. The separate local profile is preserved, and the verified pre-migration backup is available if a profile migration must be reversed.
- Evidence — [Local release receipt](../reports/acceptance/prism-v1-local.json), `dist/releases/prism-v1-local/manifest.json`, `.local/logs/release-full-check-20261213.log`.
- Open — F2, F3 and the dependent full acceptance items still require external verification. No final J documentation was created.
- Related entries — R099, R104, R105, R106, R107.

### R109 — Standalone app passed acceptance with external networking denied

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I2 and § 13, native clean-profile verification without external connectivity
- Kind — Intermediate
- Outcome — Repeated the complete local frozen-app verifier under a process sandbox that allowed loopback only. A socket probe confirmed that loopback succeeded and a non-loopback connection was denied before running the verifier. OCR, match and interview forecasts, explanations, exports, encrypted backup and restoration, profile migration, and native child-process shutdown all passed on the clean profile. The bundle inventory remained unchanged.
- External state — A new public hh.ru search still returned HTTP 403. The standard configured Cloudflare credential pair remains incomplete. I2 remains open for the live integration checks.
- Evidence — `.local/profiles/acceptance-model-loopback-v1/`, `.local/logs/model-loopback-v1-service.log`, and `.local/logs/f2-public-audit-20261213.json`.
- Related entries — R106, R107, R108.

### R110 — Live explanation response validated after clarifying the prompt

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2 and F3, §§ 7.6 and 10.2, live provider checks on synthetic inputs
- Kind — Intermediate
- Outcome — The public hh.ru search returned HTTP 403 even with the configured developer contact. The test Workers AI token could generate replies but the Gateway configuration read returned HTTP 403 with Cloudflare code 10000. The first full synthetic explanation used a string for missing_information, which correctly triggered local fallback. After the prompt specified array field types and the meaning of Q, a repeated request returned HTTP 200 and passed the production explanation validator. A separate transient failure also preserved the local fallback. Three targeted integration tests passed.
- Follow-up — Verify Gateway privacy settings with dashboard access or a token with AI Gateway Read, then complete the native forecast-card acceptance. The hh.ru search still requires a successful public response.
- Related entries — R102, R109.

### R111 — Updated Mac build verified after the live explanation fix

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I1–I4, § 13, rebuilding and retesting after the Cloudflare prompt correction
- Kind — Intermediate for I2
- Outcome — The full project check passed, including 130 Python tests. The new ad hoc signed arm64 build passed the packaged verifier on a fresh synthetic profile with external networking denied, including OCR, local inference and explanations, exports, backup, restoration, migration and resource integrity. The active local app link now selects the new build. The previous build was retained.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-cloudflare-format.json), `.local/logs/cloudflare-format-full-check.log`, and `.local/logs/model-cloudflare-format-service.log`.
- Follow-up — F2, F3 and the dependent final acceptance items remain open for the live checks in R110.
- Related entries — R109, R110.

### R112 — Confirmed the hh.ru refusal is specific to public vacancy search

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2, § 10.2, controlled live comparison of public endpoints
- Kind — Intermediate
- Outcome — A minimal vacancy search with only per_page and the configured developer contact in both user-agent headers returned HTTP 403 with error type forbidden. The public dictionaries endpoint returned HTTP 200 using the same host, transport and developer contact. The comparisons rule out an unreachable host and the optional search filters as explanations for the observed refusal. They do not establish which provider-side condition governs access to vacancy search.
- Follow-up — Obtain an explanation or approved access path from hh.ru before repeating the live vacancy snapshot acceptance.
- Related entries — R109, R110.

### R113 — Live Cloudflare explanation verified in the packaged app

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F3, §§ 7.6 and 12.3, live privacy verification and prediction explanation
- Kind — Final
- Outcome — The configured gateway returned logging disabled and cache TTL zero. The packaged API on a copy of the verified synthetic acceptance profile accepted the connection and privacy confirmation, rejected an explanation request without preview confirmation, and returned and stored a validated live Cloudflare explanation tied to the saved forecast. Repeating the same request key returned the same answer. The local numerical forecast was unchanged. The owner's matching local profile now has verified Cloudflare explanations enabled. No real applicant information was sent.
- Evidence — `.local/logs/cloudflare-live-packaged-service.log`, active build `prism-v1-cloudflare-format`, and the confirmed production API responses from the synthetic profile. Keychain replacement for the owner profile was independently verified.
- Related entries — R102, R110, R111.

### R114 — Trudvsem search and market comparison verified

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2, §§ 10.1–10.2, source replacement and live acceptance
- Kind — Final
- Outcome — Anonymous HTTPS search for «инженер» in Saint Petersburg returned 766 matches. The local API collected 30 distinct listings, stored a dated snapshot, compared it with a synthetic local vacancy and retrieved the same public listing through the single-card endpoint. The comparison had 28 complete advertised RUB ranges, below the 30-record reporting threshold. A separate live query confirmed that zero results arrive as an empty results object, which the adapter now handles as a successful empty snapshot. Synthetic tests covered pagination, salary medians and tax status, skill mentions, scheduling, importing a selected vacancy, throttling, timeouts and retention of prior snapshots.
- Evidence — [Provider contract](https://web-mbl-dev01.k8s.trudvsem.ru/opendata/api), [market integration tests](../tests/test_market_integration.py), `.local/logs/trudvsem-live-f2.log`, `.local/logs/trudvsem-live-empty.log` and `.local/logs/trudvsem-full-check.log`.
- Related entries — R112, decision 092.

### R115 — Trudvsem release bundle verified

- Date and phase — 2026-12-13, phases F and I
- Step and plan reference — F2 and I4, §§ 10.2 and 13, packaged market acceptance
- Kind — Final
- Outcome — The full project check passed 131 Python tests, the desktop checks and the secret scan. The native vacancy URL test passed. The locally signed arm64 build `prism-v1-trudvsem` passed signature verification and the packaged workflow verifier on a fresh synthetic profile. Live checks through the frozen API confirmed anonymous search, snapshot persistence after restart, comparison, card lookup and an empty query result. The active `dist/PRISM-AI.app` link selects the new build.
- Evidence — `.local/logs/trudvsem-full-check.log`, `.local/logs/trudvsem-native-tests.log`, `.local/logs/trudvsem-build.log`, `.local/logs/trudvsem-packaged-check-retry.log` and `.local/logs/trudvsem-packaged-live.log`.
- Related entries — R114 and source commit `20f3efd`.

### R116 — Built-in Trudvsem endpoint and profile override verified

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2, § 10.2, endpoint configuration and packaged verification
- Kind — Final
- Outcome — Updated the current plan, documentation index, dataset guidance and dissertation reminder to name Trudvsem. Integration tests confirmed the default, normalization of a compatible URL, rejection of invalid URLs, use of the override for search and vacancy detail, and reset without losing existing schedules or snapshots. All 131 Python tests and the full repository check passed. The signed `prism-v1-trudvsem-settings` build passed the packaged verifier. On a fresh profile it reported the built-in address and completed an anonymous live search. An edited address persisted after restarting the packaged service, and reset restored the official address.
- Evidence — `.local/logs/trudvsem-settings-full-check-retry.log`, `.local/logs/trudvsem-settings-build.log`, `.local/logs/trudvsem-settings-packaged-check.log` and `.local/logs/trudvsem-settings-packaged-live.log`.
- Related entries — R114, R115 and decision 093.

### R117 — Comparison data and offline release exercised

- Date and phase — 2026-12-13, phases E, F and I
- Step and plan reference — E5, F2 and I2, §§ 9.3–9.4, 10.1 and 13, comparison metrics and isolated acceptance
- Kind — Intermediate
- Outcome — Pinned Apache ECharts and its React binding, implemented comparisons for vacancies, candidates and market snapshots, and added optional local application pay expectations. The full repository check passed. The signed arm64 build passed the frozen verifier with public TCP blocked and loopback available. The verifier checked a confirmed forecast, synthetic comparison cohorts, stored pay observations, exports, backups, restores, migration and native child lifetime. The live synthetic Horilla export passed independently. A native click on the initial production chart exposed a rendering failure even though the data checks passed. The corrected build uses the ESM wrapper, registers the scrollable legend and confines chart errors to their panel.
- Evidence — `.local/logs/comparison-full-check.log`, `.local/logs/comparison-packaged-offline.log`, `.local/logs/comparison-horilla-live.log` and `dist/releases/prism-v1-comparisons/manifest.json`.
- Follow-up — Recheck chart rendering, disclosure controls, drill-down, keyboard access and integrated market and explanation workflows in the corrected build.
- Related entries — R106, R113, R114 and decisions 094–095.

### R118 — Signed desktop comparisons verified

- Date and phase — 2026-12-13, phases E, F and I
- Step and plan reference — E5, F2 and I2, §§ 9.3–9.4, 10.1 and 13, corrected chart rendering and integrated comparison
- Kind — Final for the comparison work, intermediate for overall acceptance
- Outcome — The signed `prism-v1-comparisons-ui` app rendered the vacancy chart in a separate native acceptance window. Its bars and accessible table showed two and one applications for the two synthetic vacancies. The metric selector switched to the RUB ranges, and the CSV control opened the native save dialog. Selecting two applicants and confirming the comparison displayed component, requirement and monthly-pay charts. From the vacancy, the market shortcut carried its selection into Trudvsem, ran an anonymous Saint Petersburg search, saved six of 766 listings and displayed salary, experience and skills charts. The salary table showed the internal 120,000–150,000 RUB range and individual market ranges with the small-sample and unknown-tax labels. Tab navigation moved between the chart's accessible tables. The full repository check passed 131 Python tests, desktop and Rust checks, and the secret scan.
- Other checks — The frozen API rejected an unconfirmed Cloudflare explanation request and stored a validated live explanation without changing the numerical forecast. A live Trudvsem request populated six cards and the structured experience comparison. The local synthetic Horilla export passed. The source inventory matched 21 artifacts across 11 sources, and the synthetic release checker confirmed 200,000 applications in the four frozen partitions and 1,200 fairness pairs.
- Evidence — `.local/logs/comparison-full-check-final.log`, `.local/logs/comparison-ui-build.log`, native acceptance profile `.local/profiles/acceptance-comparisons-ui-v2/`, `.local/logs/comparison-integrations-live.log`, `.local/logs/comparison-horilla-live.log`, `.local/logs/final-source-inventory-check.log` and `.local/logs/final-dataset-check.log`.
- Related entries — R117, R113 and R114.

### R119 — Release candidate and installed workflow accepted

- Date and phase — 2026-12-13, phases A–I
- Step and plan reference — H2, H3 and I2, §§ 12–15, accept the corrected release and reconcile evidence for the older implementation checks
- Kind — Final for the named stages
- Outcome — Verified the exact active signed bundle after the chart fixes using a clean synthetic profile and a network sandbox that allowed loopback and denied public TCP. The packaged verifier repeated OCR, local forecasts, comparison, export, encrypted backup, restore, the prior-schema upgrade and native child shutdown. A separate scripted walkthrough imported reviewed PDF, DOCX and TXT evidence, distinguished a confirmed skill, an accepted equivalent and an unsupported mention, and exercised screening, assessment, interview and an independent rejection with a human reason. R118 records the native chart interactions and live integration checks.
- Checklist review — Reconciled supported implementation checkboxes against the prior published records and the new release tests. The infrastructure checks use R003–R011, the data and notebook checks use R019–R039 and the current inventory and release validation, and the model checks use R092, R094, R095 and R099–R103. Application, storage, privacy and integration checks use R061–R080, R106–R118 and the current release walkthrough. Specific requirements with missing or partial evidence retain their open status. Phase J stays with the owner.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-comparisons-ui.json), `.local/logs/comparison-final-packaged-offline.log`, `.local/logs/engineering-walkthrough-release.log`, `.local/logs/final-source-inventory-check.log` and `.local/logs/final-dataset-check.log`.
- Related entries — R025, R039, R099, R113, R114, R117 and R118.

### R120 — Forecast history and selected reports verified in the signed app

- Date and phase — 2026-12-13, phases E, H and I
- Step and plan reference — E4, E5, H3 and I2, §§ 8.2, 9.3–9.4, forecast history, report jobs and chart export
- Kind — Final for the changes in this entry
- Outcome — Verified two saved forecast checkpoints in the signed macOS app, including the Q bounds and component charts, test metrics, model and dataset version, and separate applicant context. The analytics button queued a report, displayed progress and cancellation, and posted a completed row to the background jobs panel. The selected response chart saved a native 1684 × 1190 PNG inside the acceptance folder.
- Automated checks — The complete project check passed 131 Python tests and the desktop, contract, formatting, Rust and secret checks. The frozen verifier validated paginated history at match and interview, an empty history for a separate application, the queued report against the synchronous calculation, selected CSV/PDF/PNG output, local OCR and the engineering evidence walkthrough. It repeated backup, restore, migration and native child shutdown with public TCP denied. The test fixture also verified cancellation before calculation and missing chart page handling.
- Research evidence — The approved final assessment records MAE/RMSE/R² for P, V and Q and ROC-AUC, PR-AUC, log loss, Brier and calibration for A and R12. The verified D3 report contains the five-seed prediction spread and combined E regression. The pinned environment uses Python 3.12.13 and PyTorch 2.15.0 on macOS arm64.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-forecast-history.json), `.local/logs/forecast-history-full-check.log`, `.local/logs/forecast-history-packaged-offline.log` and `.local/acceptance/ui-history-v1/vacancy-responses-native.png`.
- Related entries — R092, R099, R118, R119 and decisions 097–098.

### R121 — Source transfers and retention evidence audited

- Date and phase — 2026-12-13, phases B, C and D
- Step and plan reference — B6, C5 and D3, §§ 3.2, 5.1 and 6.4, release probability evidence, generator sensitivity and support for time-to-event metrics
- Kind — Final for the three named audits
- Probability profiles — Reconstructed nine parameter families and 40 parameter settings from the frozen release. The two transferred shapes come from screening-200k experience and HRMD hire-to-join delays. Each has one eligible source under the reviewed scopes. The recorded weights, underlying distributions and scenario fallback can be replayed against the original checksums.
- Productivity sensitivity — Reused the same 10,000 training applications and simulated noise at ability loadings 0.08, 0.20 and 0.34. Spearman correlation of early match with potential P was 0.1413, 0.2184 and 0.2408. Correlation with potential Q was 0.1017, 0.1511 and 0.1770. The paired comparison measures sensitivity to a simulator assumption.
- Survival support — The synthetic selection cohorts have 46–96 observed exits and 218–412 right-censored starts, below the minimum of 100 exits. The three external tables have 103, 387 and 16,628 valid dated exits by source status, with 126, 1,467 and 33,372 working rows whose censoring dates are unverified. Two sources contain exit dates alongside a non-exit status. The eligibility report enumerates these cases and leaves C-index and time-dependent Brier unavailable for those cohorts.
- FairCV availability — The author publishes the FairCVdb input as an object-array NumPy archive. The author instructions load it via pickle. The tabular mirror search found derived implementations and unrelated datasets, so the original optional external audit remains pending a verifiable tabular export. [Author repository](https://github.com/BiDAlab/FairCVtest)
- Evidence — [Probability profiles](../data/processed/source_probability_profiles/synthetic-v1/profiles.json), [Productivity sensitivity](../reports/evaluation/productivity-sensitivity-v1.json), [Survival support](../reports/evaluation/survival-support-v1.json) and `.local/logs/source-probability-audit-check.log`.
- Related entries — R033, R092, R099 and decision 099.

### R122 — Vacancy cost and duration estimates replayed and verified in the signed app

- Date and phase — 2026-12-13, phases E, H and I
- Step and plan reference — E4, E5, H3 and I2, §§ 6.3 and 9.3, stored estimates and stage history
- Kind — Final for this implementation
- Artifact checks — Verified all five cost and duration model files against the final evaluation. Replayed 25 validation-selection snapshots from five checkpoints. The packaged inference calculation agreed exactly with the development calculation for both targets. The existing candidate-v2 quality weights and dataset were reused.
- Native checks — On a separate synthetic profile, opened an interview forecast, verified its two estimates and the message explaining why E was unavailable, and expanded the earlier match record with its own estimates, key factors, stage and dataset. The reference available and unavailable cases passed the regression tests. The frozen packaged service preserved the two estimates through backup and restore, in the loopback-only test. The complete project check passed with 132 Python tests and the desktop, contract, formatting, Rust and secret checks.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-staffing-projection.json), `.local/logs/staffing-projection-full-check.log`, `.local/logs/staffing-projection-replay.log` and `.local/logs/staffing-projection-packaged-offline.log`.
- Related entries — R099, R120 and decision 100.

### R123 — Model rollback verified in an isolated registry

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D6, § 7.5, activation and rollback
- Kind — Final for the rollback checks
- Outcome — Activated two fixture versions and switched back to the earlier one. Rejected a version whose final test failed and an artifact whose weights failed the manifest checksum. Both failures preserved the active version. The five release inference tests passed.
- Evidence — `.local/logs/model-registry-rollback-check.log`, [rollback regression](../tests/test_release_inference.py) and the approved [release manifest](../ml/artifacts/candidate-v2/manifest.json).
- Related entries — R092, R099, R100 and decision 101.

### R124 — Small-cohort comparisons and local recovery verified

- Date and phase — 2026-12-13, phases E, G and I
- Step and plan reference — E5, E6, G1 and I2, §§ 9.4–9.5 and 11, recruiter charts, export controls and storage recovery
- Kind — Final for the named fixes and acceptance cases
- Outcome — Verified the updated signed macOS bundle. Its frozen service preserved forecasts, encrypted backups and restored data with public TCP denied. Forecast inclusion stayed off until selected, and the archive contained the expected Q when included. Cleanup removed only expired artifacts and resumed a failed file removal at the next profile startup. The full repository check passed 134 Python tests, and the final layout changes passed the desktop production build and strict signature validation.
- Native acceptance — Created a synthetic draft, opened a DOCX through the native dialog, reviewed and corrected its candidate name, and completed import. The long Russian vacancy title wrapped at the standard window width and stayed visible when enlarged. A wide table scrolled within its own container. The three-start chart showed the measured case and gaps for the other two, and the series controls reflected visibility. Saved an encrypted backup in the repository. An incorrect password was rejected. The correct password opened the verified-profile preview and an explicit confirmation switched the acceptance profile. Both profile databases passed integrity checks and retained the same three vacancies, four candidates, three applications and identical original attachment.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-recruiter-ui.json), `.local/logs/recruiter-layout-full-check.log`, `.local/logs/recruiter-ui-offline.log` and `.local/logs/recruiter-ui-restore-profile.log`.
- Related entries — R118–R120 and decisions 102–104.

### R125 — Source proxy recovery and group calibration audited

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D5, § 7.4, source fairness proxy and calibration audit
- Kind — Final for the named independent source audit
- Outcome — Reproduced the aggregate report on 18,180 held-out records from the frozen `ai-fair-recruitment` split. Balanced accuracy for recovery from professional tabular fields was 0.3333 for gender and 0.3373 for age band, against a three-group reference of 0.3333. Group calibration error on the source selection label ranged from 0.0111 to 0.0227 for gender and 0.0015 to 0.0022 for age bands. The text replay removed explicitly labeled age, gender, full name and address fields. A short name header and career-gap prose survived the general text projection, so implicit proxy risk remains. The prior R099 counterfactual test covers explicit age only. The approved outcome predictor and its release artifacts were reused unchanged.
- Evidence — [Aggregate audit](../reports/evaluation/source-fairness-v1.json), [group comparison plot](../reports/evaluation/source-fairness-v1.svg) and `.local/logs/source-fairness-audit-check.log`.
- Related entries — R099, R121 and decision 105.

### R126 — Source transfer support and profile plots replayed

- Date and phase — 2026-12-13, phases B and C
- Step and plan reference — B4 and B6, §§ 3.2 and 5.1, acquired sources, dataset profile graphs and transfer scope
- Kind — Final for the named checks
- Outcome — Revalidated 21 acquired artifacts from 11 sources against the inventory. Checked 11 profile manifests and 149 chart sets with PNG, SVG and underlying data. Applicable sources have histogram and density panels, boxplots, categorical shares with counts, missingness, association heatmaps and conditional plots.
- Transfer support — The undated screening training partition provided 140,000 experience observations with zero missing values or duplicate complete rows. The three bands contain 102,004, 33,000 and 4,951 records, and 45 remain outside the bands. The HRMD training fold provided 350 complete hire-to-join date pairs from February 2018 through March 2023. The observed interval is 1–15 calendar days, with no reversed dates or duplicate complete rows. Both shapes remain limited to the documented scenario transfers. All three dated external retention sources lack a verified observation cutoff for continued employment.
- Evidence — [Source inventory](../data/sources/inventory.json), [Transfer support](../reports/evaluation/source-transfer-support-v1.json), `.local/logs/source-profile-artifact-audit.log` and `.local/logs/source-transfer-support-check.log`.
- Related entries — R121 and decision 106.

### R127 — Product guides and tabular diagnostics published

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D5 and J1, §§ 7.3 and 16
- Kind — Final for the named guides and the tabular replay
- Outcome — Added the setup, recruiter, architecture, dictionary, metrics, security, integration and model references. The full repository check passed 134 Python tests, and release validation matched 200,000 applications and 1,200 fairness pairs. In each of the five stage studies, verified artifact digests, matched earlier validation predictions and checked SHAP additivity. Published grouped permutation, SHAP summary quantiles and binned dependence on at most 768 validation records per stage.
- Evidence — [Guides](README.md), [Attribution data](../reports/evaluation/tabular-attribution-v1.json), [Attribution charts](../reports/evaluation/tabular-attribution-v1.svg) and `.local/logs/j-full-check.log`.
- Related entries — R099, R124, R126 and decision 107.

### R128 — Setup verification repeated on a clean profile

- Date and phase — 2026-12-13, phase J
- Step and plan reference — J2, §§ 13 and 16
- Kind — Final for the packaged command and frozen data verification
- Outcome — The documented bundle verifier passed with the active signed build and a clean synthetic profile. The run checked forecasts and history, vacancy and application comparisons, forecast export, cache cleanup, OCR, encrypted backup, restore, migration and native child lifetime. The first attempt was denied local service startup under the shell sandbox. The rerun with loopback permission passed.
- Evidence — `.local/logs/j-release-verified-v1.log`, [active release receipt](../reports/acceptance/prism-v1-recruiter-ui.json) and [setup guide](SETUP.md).
- Related entries — R124 and R127.

### R129 — Small match cohorts and metric provenance covered by regression checks

- Date and phase — 2026-12-13, phases D and E
- Step and plan reference — D5 and E5, §§ 9.4 and 12.2
- Kind — Intermediate for the release
- Outcome — Changed the source and desktop builds to expose individual match observations, keeping missing scores distinct from measured scores. The model-quality report gives the dataset, evaluation fold, generator release and target. The full repository check passed 135 Python tests together with desktop, Rust and contract checks. The active signed app previously verified in R128 predates this source change.
- Evidence — [Analytics regression](../tests/test_local_analytics.py), [Forecast regression](../tests/test_local_forecast.py) and `.local/logs/match-cohort-full-check-final.log`.
- Related entries — R124, R128 and decision 108.

### R130 — Dataset report publication and documentation links verified

- Date and phase — 2026-12-13, phases C and J
- Step and plan reference — C6 and J3, §§ 5.1, 7.5 and 16
- Kind — Final for dataset report publication, intermediate for final acceptance
- Outcome — Published the aggregate profile, plot files and standalone HTML from the existing synthetic-v1 release. Repeating publication reused the same digest and index entry. Checked local links in the new guides and changelog. The plan now references the verified group diagnostics and the standard-window, enlarged-window and long-title checks.
- Evidence — [Dataset report](../reports/synthetic/runs/a75d9b9a3463aa75/realism.html), [Index](../reports/index.md) and `.local/logs/j-dataset-report-retry.log`.
- Related entries — R124, R127 and decision 109.

### R131 — Completed training reports integrated into the report index

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D3 and D6, § 7.5
- Kind — Final for the publication mechanism
- Outcome — An isolated fixture published a chart and its verified report, preserved the resumable copy, rejected an altered chart, and reused its index entry on retry. The release and prior training stayed untouched. The shell could not expose Apple Metal to the optional training preflight, so this verification exercised publication independently of fitting.
- Evidence — [Training runner](../ml/training/full_run.py) and `.local/logs/j-report-index-fixture.log`.
- Related entries — R130 and decision 110.

### R132 — Missing comparison rows and model cards verified

- Date and phase — 2026-12-13, phases D, E and J
- Step and plan reference — D6, E5 and J3, §§ 7.5, 9.4 and 16
- Kind — Final for the source layout and deployed model card supplement
- Outcome — The comparison table remains available with all scores missing. The rendering check confirmed that each retained record can be opened with a keyboard-accessible button, and a truly empty cohort has no table. The production desktop build succeeded. The deployed model supplement records separate per-stage test metrics, assessment counts and scope for both installed bundles. Validation estimates point to the separate model-selection manifest.
- Evidence — [Model cards](MODEL_CARDS.md), [comparison component](../apps/desktop/src/ComparisonChart.tsx) and `.local/logs/chart-unmeasured-rows-verified.log`.
- Related entries — R122, R129 and decision 111.

### R133 — Active application retention preview verified

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I1 and I4, § 13
- Kind — Intermediate for storage recovery
- Outcome — Verified the active bundle signature and previewed removal of 19 superseded generated app bundles. The isolated fixture selected only recorded build directories and retained active and unrecorded paths.
- Evidence — [Cleanup command](../scripts/prune_macos_apps.py) and `.local/logs/prune-macos-preview.log`.
- Related entries — R128 and decision 112.

### R134 — Twelve source tables staged from verified folds

- Date and phase — 2026-12-13, phases B and J
- Step and plan reference — B3, B4 and J3, § 3.2
- Kind — Final for the staging workflow
- Outcome — Materialized 283,251 training-fold rows across 12 distinct typed Parquet tables. Verified all file digests, row counts and output columns against their staging manifests. A separate fair-selection test fold exercised partition selection. The raw source files, synthetic release and trained models were preserved.
- Evidence — [Reproducible command](DATASETS.md#локальные-промежуточные-таблицы), [Aggregate staging receipt](../reports/evaluation/source-staging-v1.json), `.local/logs/prism-source-train-v2.log` and `.local/logs/prism-source-test-v1.log`.
- Related entries — R126 and decision 113.

### R135 — Rebuilt, verified and activated the sole retained macOS application

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I1, I2, I4 and J3, §§ 12–13
- Kind — Final for the packaged release and retention change
- Outcome — Removed 19 superseded generated app packages after owner confirmation and preserved their manifests. The complete build succeeded with more than seven GiB available. Verified the newly signed arm64 app on a separate synthetic profile before atomically switching the active link. Checked measured and missing match observations, local forecasts, typed resume evidence, export, OCR, encrypted backup, restore, migration and native child lifetime. Removed the prior active package after verifying the new link. Exactly one generated app package remains in the release and acceptance directories.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-current-acceptance.json), `.local/logs/prism-v1-current-verified.log`, `.local/logs/prune-macos-applied.log` and `.local/logs/prune-macos-after-activation.log`.
- Related entries — R129, R132, R133 and decision 112.

### R136 — Analytics provenance shown in the workspace and exported charts

- Date and phase — 2026-12-13, phases D, E and J
- Step and plan reference — D5, E5 and J3, §§ 9.4 and 12.2
- Kind — Final for the report presentation, intermediate for full provenance coverage
- Outcome — The workspace distinguishes local activity, synthetic evaluation, source benchmarks and scenarios. The rendered PDF preserves the actual evaluation fold and generator release and omits the irrelevant operational date range. The focused forecast and analytics suite passed with four tests. The repository check passed 135 tests before the final PDF assertions were added.
- Evidence — [Workspace report](../apps/desktop/src/Analytics.tsx), [Export](../services/api/chart_export.py), `.local/logs/analytics-origin-full-check.log` and `.local/logs/analytics-origin-final.log`.
- Related entries — R129 and decision 114.

### R137 — Research model cards replayed from the verified training comparison

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D6 and J3, §§ 0.2, 7.5 and 16
- Kind — Final for model card indexing
- Outcome — Replayed 715 fitted comparison variants from the frozen fresh-v1 report and reproduced the published card catalog exactly. The 930 evaluated target entries retain their metric, fold, seed, label origin and sample count. Research variants are linked separately from the two deployed bundles.
- Evidence — [Model cards](MODEL_CARDS.md), [Research catalog](../reports/models/training/v1/research-model-cards.json), `./.venv/bin/python -m ml.evaluation.research_model_cards --check`.
- Related entries — R132 and decision 115.

### R138 — Source-to-model provenance verified against frozen manifests

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D6 and J3, §§ 0.2 and 5.2
- Kind — Final for verification of the published lineage chain
- Outcome — Replayed source versions, acquisition dates and terms, dataset and label origin, seed, generator configuration hashes and both deployed model links. The release receipt regenerated identically, with no changes to the dataset or approved artifacts.
- Evidence — [Lineage receipt](../reports/evaluation/release-lineage-v1.json), `./.venv/bin/python -m ml.evaluation.release_lineage --check`.
- Related entries — R126, R134, R137 and decision 116.

### R139 — Fresh signed bundle passed the report provenance check

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 12–13
- Kind — Final for the signed release containing the report presentation changes
- Outcome — Rebuilt the arm64 application and verified the signed candidate in a separate synthetic profile. Read the generated PDF from the packaged service and confirmed the synthetic test fold, dataset and absence of the operational date range. The complete packaged verifier passed forecast, matching, export, backup, restore, migration and native child lifetime. Switched the active app and kept one generated app bundle.
- Evidence — [Active release receipt](../reports/acceptance/prism-v1-report-provenance.json), `.local/logs/prism-v1-report-provenance-verified.log` and `.local/logs/prism-v1-report-provenance-retention.log`.
- Related entries — R135–R138.

### R140 — Individual stage durations verified for small cohorts

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4 and 16
- Kind — Final for the duration display and regression coverage
- Outcome — Added individual completed intervals in vacancy charts and analytics. Checked that the API medians retain the same denominators as the interval rows. Rendered a cohort with two applications and three intervals, including a same-day transition, and verified keyboard-accessible record controls. Cohorts of 30 or more retain the summary view. Updated the metric guide to identify the local, development, calibration, release-test and external-source cohorts.
- Evidence — [Duration charts](../apps/desktop/src/Analytics.tsx), [API regression](../tests/test_local_analytics.py), [Metrics guide](METRICS_AND_LABELS.md), `.local/logs/small-stage-duration-render.log` and `.local/logs/small-stage-duration-build.log`.
- Related entries — R129, R139 and decision 117.

### R141 — Workspace focus and vacancy chart drill-down implemented

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4–9.5
- Kind — Intermediate for accessibility and native acceptance
- Outcome — Added a visible-on-focus skip action and restored keyboard focus to the named main landmark when the user opens a different workspace or record. Enabled application drill-down from individual stage-duration and matching rows in the vacancy view. The full repository check passed 135 Python tests and desktop and Rust checks.
- Evidence — [Workspace navigation](../apps/desktop/src/App.tsx), [Vacancy charts](../apps/desktop/src/Analytics.tsx) and `.local/logs/workspace-focus-final-check.log`.
- Related entries — R132, R140 and decision 118.

### R142 — Keyboard navigation checked in the signed macOS release

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 9.5 and 12.1
- Kind — Final for the tested navigation, intermediate for full manual accessibility acceptance
- Outcome — Built the updated Tauri shell and compared all 7,796 paths with the prior release. Only the shell executable changed. In an isolated native window, Tab revealed the skip action and its focus outline. Space activated it and the next Tab reached the first overview action. In Vacancies, the next Tab focused the create button and Space opened its form. The packaged verifier passed from a separate profile, including OCR, forecasts, comparison exports, encrypted backup and restore. Activated the checked app and retained one generated release bundle.
- Evidence — [Active release receipt](../reports/acceptance/prism-v1-keyboard.json), `.local/logs/prism-v1-keyboard-verified.log` and `.local/logs/prism-v1-keyboard-retention.log`.
- Related entries — R139–R141.

### R143 — Individual chart observations export in CSV, PDF and PNG

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4 and 12.1
- Kind — Final for the observation export feature, intermediate for full chart acceptance
- Outcome — Added individual observation export controls for match, stage duration and observed outcomes. Tested stage-duration CSV against every corresponding API row and confirmed the PDF and PNG exclude the summary selection. Chart labels retain stage and application identity across pages without exposing raw application IDs in PDF and PNG. The full repository check passed 135 Python tests and the contract, desktop and Rust checks.
- Evidence — [Export regression](../tests/test_local_analytics.py), [Workspace export controls](../apps/desktop/src/Analytics.tsx), `.local/logs/observation-export-final-check.log`.
- Related entries — R140 and decision 119.

### R144 — FairCV professional and audit-only tables extracted

- Date and phase — 2026-12-13, phases B, D and J
- Step and plan reference — B4, D5 and J3, §§ 3.2 and 7.4
- Kind — Final for the supplemental structured corpus
- Outcome — Matched the 203,041,354-byte FairCVdb archive to its publisher LFS checksum. Extracted nine professional columns and separate synthetic audit grouping keys for 19,200 training profiles and 4,800 publisher test profiles without loading the pickle. Verified CSV schemas, fold counts and output hashes, and recorded aggregate differences by group. Excluded names, text, photos, embeddings and score outcomes. The prior frozen source registry and release provenance still validate.
- Evidence — [Publisher](https://github.com/BiDAlab/FairCVtest), [Official pointer](https://raw.githubusercontent.com/BiDAlab/FairCVtest/master/data/FairCVdb.npy), [Structured receipt](../reports/evaluation/faircv-structured-v1.json) and `./.venv/bin/python -m ml.data_generation.faircv_structured --check`.
- Related entries — R121, R134, R138 and decision 120.

### R145 — Signed observation export verified and J3 evidence reconciled

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2, I4 and J3, §§ 12–16
- Kind — Final for the observation export release, intermediate for J3
- Outcome — The signed application exported an individual duration cohort in CSV, PDF and PNG on the synthetic profile. Verified report provenance, matching, local forecasts, OCR, cache retention, encrypted backup, restore, migration and native child lifetime. Activated the candidate only after verification. Indexed the evidence for the § 15 criteria and the external datasets used by source-level metrics. Full native accessibility and the remaining chart variants still require acceptance.
- Evidence — [Active release receipt](../reports/acceptance/prism-v1-observation-export.json), [J3 evidence audit](RELEASE_ACCEPTANCE.md), [Metric cohort definitions](METRICS_AND_LABELS.md) and `.local/logs/prism-v1-observation-export-verified.log`.
- Related entries — R139, R142–R144.

### R146 — Small activity cohorts and matching sources made inspectable

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.3–9.4
- Kind — Final for the implemented source and activity views, intermediate for full chart and provenance acceptance
- Outcome — Added individual funnel stages, response dates, vacancy closings, operational cost and duration drill-down in small cohorts. Regression checks reconcile every exposed funnel and date-bucket count and the selected CSV cohort with the source rows. Also exposed separate calculation inputs, specialist confirmations and linked source documents in the application match view. Neither the trained models nor the dataset changed.
- Evidence — [Analytics regression](../tests/test_local_analytics.py), [Matching provenance](../apps/desktop/src/Matching.tsx) and `.local/logs/cohort-and-provenance-check.log`.
- Related entries — R134, R140, R143 and decision 121.

### R147 — Skill-coverage observations verified on a small cohort

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.3–9.4
- Kind — Final for application-level skill coverage, intermediate for chart acceptance
- Outcome — The regression verifies application identifiers in the report and selected CSV, preserves the unknown evidence status, and reconciles observations with the vacancy-level counts.
- Evidence — [Analytics regression](../tests/test_local_analytics.py) and `.local/logs/skill-observations-check.log`.
- Related entries — R146 and decision 122.

### R148 — Signed small-cohort release verified and activated

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 9.4 and 12.1
- Kind — Final for the packaged checks listed in the receipt
- Outcome — The clean profile run verified individual funnel and response records, frozen inference and model provenance, scoped observations exports, reviewed resume evidence, encrypted recovery, profile migration and the native child lifetime. The verified release became the active local app. Two superseded bundles were removed and their manifests retained.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-bcb5805.json) and `.local/logs/prism-v1-bcb5805-verify.log`.
- Related entries — R142, R143, R146 and R147.

### R149 — Forecasts expose their original model and matching references

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E4 and J3, §§ 0.1–0.2, 9.3 and 12.2
- Kind — Final for forecast provenance in source, intermediate for release acceptance
- Outcome — Forecast cards and paginated history show the dataset, feature schema, manifest checksum and matching snapshot stored for the prediction. Local integration tests verify exact values against the model manifest and saved matching record using both stubbed and approved predictors, cross-check the current response against history, and verify the response after reopening the profile.
- Evidence — [Forecast regression](../tests/test_local_forecast.py) and [Packaged acceptance assertions](../scripts/verify_macos_bundle.py).
- Related entries — R139, R148 and decision 123.

### R150 — Forecast provenance verified in the signed macOS release

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 9.3 and 12.2
- Kind — Final for packaged forecast provenance
- Outcome — The packaged verifier matched the dataset to forecast history and the feature schema to the signed bundle, the forecast manifest hash to the embedded model, and the matching snapshot identifier to the saved matching snapshot. Match and interview history carried the same model hash. The full repository check passed all 135 Python tests, and the checked app was activated.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-4918a97.json).
- Related entries — R148, R149 and decision 123.

### R151 — Scoped vacancy chart exports checked against their aggregates

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, § 9.4
- Kind — Final for the four scoped chart exports in source
- Outcome — Added separate exports for the vacancy funnel, activity trend, match distribution and median stage durations. The general analytics trend uses the same selector. The regression compares CSV rows with the displayed aggregate selection and checks the PDF trend's axis, legend and two plotted series.
- Evidence — [Analytics regression](../tests/test_local_analytics.py) and `.local/logs/scoped-vacancy-charts-check.log`.
- Related entries — R143, R147 and decision 124.

### R152 — Chart export selectors passed desktop type checking

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, § 9.4
- Kind — Final for the desktop build fix
- Outcome — Corrected a duplicate selector name reported by TypeScript. The vacancy overview and the comparison dashboard now reference their respective selector definitions.
- Related entries — R151.

### R153 — Scoped trend export verified in the active macOS build

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 9.4 and 12.1
- Kind — Final for packaged trend export
- Outcome — The frozen service's selected trend CSV contained only the response and closure series. Its response total matched the opening cohort and its PDF fit the two series on one page. The full packaged workflow and repository check passed, and the signed app became the active release.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-5689715.json).
- Related entries — R151–R152 and decision 124.

### R154 — macOS app symlink launch failure reproduced and addressed

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 12.1 and 13
- Kind — Intermediate for macOS acceptance
- Outcome — Directly executing the binary through the active app symlink reproduced a startup abort with `resources_unavailable`. The runtime now resolves the executable's real bundle path and uses its companion resources. The packaged verifier now exercises the symlink route separately. The native window inspection did not yield a usable window, so manual accessibility acceptance remains open.
- Evidence — `.local/logs/j3-native-flows.log`, [Runtime](../apps/desktop/src-tauri/src/runtime.rs), and [Packaged verifier](../scripts/verify_macos_bundle.py).
- Related entries — R142, R153 and decision 125.

### R155 — Native decision flow and signed symlink launch verified

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 12.1 and 13
- Kind — Final for the named native flows and packaged launch
- Outcome — In the signed app on an isolated synthetic profile, Tab reached the event save button from the reason field and Return moved the application from interview to offer. The decision appeared with its reason in history. A fresh offer forecast displayed its score, interval, model and synthetic-v1 provenance. The full packaged verifier then confirmed that both the direct and symlink launches created and locked their intended profiles. The harness bypasses the macOS window-restoration prompt only for the acceptance process.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-c33f475.json), `.local/logs/prism-v1-c33f475-native-isolated.log` and `.local/logs/prism-v1-c33f475-native-sample.log`.
- Related entries — R118, R124, R142, R154 and decision 125.

### R156 — Forecast chart keyboard controls checked and text sizing implemented

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E6 and J3, §§ 9.4–9.5 and 12.1
- Kind — Final for the tested chart interaction, intermediate for full accessibility acceptance
- Outcome — On the signed macOS app, Tab reached the history disclosure and the Q-series switch, Space toggled the series, and the switch had a visible focus outline. Tab then reached the exact-values disclosure, and Space exposed all three stage rows with their forecast and interval values in the accessibility tree. Added the keyboard-operable text-size setting and scaled the chart text and plot area.
- Evidence — [Chart](../apps/desktop/src/ComparisonChart.tsx), [Settings](../apps/desktop/src/Settings.tsx) and `.local/logs/text-size-accessibility-check.log`.
- Related entries — R142, R155 and decision 126.

### R157 — Model metrics remain readable with large text

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E6 and J3, §§ 9.5 and 12.1
- Kind — Intermediate for full accessibility acceptance
- Outcome — The signed window exposed the text-size control through Tab, displayed 125% and 150%, and restored the starting preference of 100%. At 125%, the unstyled model metrics table had overlapping headings. It now uses the workspace table styling, explicit column headers and a named, keyboard-focusable scroll region.
- Evidence — [Model metrics table](../apps/desktop/src/Settings.tsx) and `.local/logs/text-size-table-check.log`.
- Related entries — R156 and decision 126.

### R158 — Enlarged model metrics verified in the active macOS app

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 9.5 and 12.1
- Kind — Final for text sizing and the model metrics table, intermediate for full accessibility acceptance
- Outcome — In the signed window at 150%, the model metrics rows were separated and their wider columns were available in a named scrolling region. Tab moved to that region and its focus outline remained visible. The initial 100% preference was restored. The frozen verification and all repository checks passed. The release reuses the previous verified resources, with only the rebuilt native shell differing in the signed inventory.
- Evidence — [Release receipt](../reports/acceptance/prism-v1-8ca4b4f.json).
- Related entries — R155–R157 and decision 126.

### R159 — Small vacancy comparison cohorts expose their application rows

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, § 9.4
- Kind — Final for the implemented application details
- Outcome — The vacancy comparison lists each response date, active stage and stored score for small cohorts on the selected page. The rows link to the application and use a separate scoped export. The regression reconciles the detail rows with the comparison totals and checks that the exported identifiers are the same.
- Evidence — [Analytics regression](../tests/test_local_analytics.py) and `.local/logs/vacancy-comparison-observations-check.log`.
- Related entries — R147, R153 and decision 127.

### R160 — Functional completion reconciled against section 15

- Date and phase — 2026-12-13, phase J
- Step and plan reference — J3, §§ 0.1, 9.4–9.5, 12.1 and 15
- Kind — Final for the owner's functional acceptance scope
- Outcome — Reconciled all remaining checkboxes with the model and data manifests, regression results and the macOS workflow receipts. The repository check passed 135 Python tests plus desktop, contract and Rust checks. The plan now records the verified scope, with further visual refinement left to the owner.
- Evidence — [Section 15 acceptance matrix](RELEASE_ACCEPTANCE.md) and `.local/logs/vacancy-comparison-observations-check.log`.
- Related entries — R099, R118, R124, R138, R150, R153, R155 and R158–R159.

### R161 — Final functional build verified and activated

- Date and phase — 2026-12-13, phase J
- Step and plan reference — J3, §§ 12.1, 13 and 15
- Kind — Final release verification for functional acceptance
- Outcome — The rebuilt package passed the full frozen verification on retry after an initial service startup timeout. The packaged comparison returned the expected three applications, and the approved model matched the preceding package. The verified app was activated and the superseded bundle removed with its manifest retained.
- Evidence — [Final release receipt](../reports/acceptance/prism-v1-887b23f.json).
- Related entries — R159–R160 and decision 128.

### R162 — Synthetic-v2 generator pilot demonstrates feature-based signal

- Date and phase — 2026-12-14, synthetic-v2 experiment, K1
- Step and plan reference — K1, §§ 5.2–5.4, 6.2 and 7.1
- Kind — Final for the K1 generator design and pilot; intermediate for the complete v2 experiment
- Outcome — Created independent v2 generator and quality-label configs and added version-aware generation. A controlled multi-seed pilot evaluated all five targets using match-stage skill, experience and qualification evidence plus role and seniority. Each tabular reference model fit only 8,400 train rows; binary thresholds were selected on 900 validation-calibration rows and evaluated on a separate 900 validation-selection rows. Across three 12,000-application cohorts, `potential_P` MAE averaged 0.050 and 82.4% of estimates were within ±0.10; `potential_V` MAE averaged 0.089 and 74.9% were within ±0.10; `potential_Q` MAE averaged 0.088 and 70.4% were within ±0.10. For the binary targets, mean ROC-AUC was 0.860 for `potential_A` and 0.837 for `potential_R12`; after threshold calibration, mean balanced accuracy was 0.773 and 0.759 respectively. Across seeds, mean AUC in each role slice was at least 0.830 for A and 0.804 for R12. Role-level continuous results vary: installation V was about 69.6% within tolerance and technical-procurement Q about 66.2%. Earlier, weaker v2 settings had materially higher P/V/Q errors and lower A/R12 AUC. These results justify the revised educational simulator settings, but are not final neural-network test results or evidence of real-world accuracy.
- Evidence — [Pilot report and role slices](../reports/synthetic/v2/pilot/pilot-v2.md) · [Detailed metrics and observed-outcome coverage](../reports/synthetic/v2/pilot/pilot-v2.json) · v1 reference metrics in the same report.
- Reproduction — `./.venv/bin/python -m ml.data_generation.synthetic_v2_pilot`
- Related entries — Decision 129 and K1.

### R163 — Dataset build dashboard and training dataset selector implemented

- Date and phase — 2026-12-14, synthetic-v2 experiment, K2/K4 preparation
- Step and plan reference — K2 and K4, § 17
- Kind — Implementation complete; full dataset build and v2 model training intentionally not started
- Outcome — Added a short synthetic-v2 build command with a live terminal view of generated and validated application counts, split, percentage, elapsed time and estimated finish. It writes `build.log`, `progress.json` and a completion summary under `.local/dataset-builds/` and refuses to replace an existing release. Added `--dataset` selection to the full model-training command; synthetic-v2 will get separate project-local preprocessing statistics, stage matrices and text vectors, with dataset version and manifest/checksum recorded in the run receipt. The existing synthetic-v1 training artifacts remain on their original paths. The v1 preflight verified the existing inputs through to the host's Apple Metal availability check; this environment does not expose MPS, so it could not complete that final device check. No full v2 release or training run was launched.
- Evidence — [Build dashboard](../ml/data_generation/build_dashboard.py) · [Dataset-aware training queue](../ml/training/full_run.py) · [Stage input preparation](../ml/modeling/stage_data.py) · `ruff check`, `bash -n`, CLI help and `git diff --check` passed.
- Related entries — Decision 130, K2 and K4.

### R164 — Dataset build progress quota lookup corrected

- Date and phase — 2026-12-14, synthetic-v2 experiment, K2
- Step and plan reference — K2 build command and progress reporting
- Kind — Intermediate verification; full synthetic-v2 release not started
- Outcome — The first build attempt exposed that the frozen population receipt stores application counts under each partition rather than at the top level. The progress total now sums those partition counts. A complete acceptance-profile build succeeded and reported 2,400/2,400 generated and validated applications across all four partitions. The failed v2 attempt stopped before publishing a release; no `data/synthetic/v2/manifest.json` exists.
- Evidence — `.local/k1/build-smoke-20261214/manifest.json` (local acceptance output; not tracked).
- Related entries — R163, Decision 130 and K2.

### R165 — Synthetic-v2 training path reviewed

- Date and phase — 2026-12-14, synthetic-v2 experiment, K4 preparation
- Step and plan reference — K4 dataset-aware training orchestration
- Kind — Static path review; no model fitting started
- Outcome — Confirmed `scripts/train.sh --dataset synthetic-v2 --run-id synthetic-v2-full` selects the v2 release, validates its manifest and file hashes, and prepares separate v2 preprocessors, stage matrices and train/validation E5 vectors before scheduling the model comparisons. The aggregate report now labels its validation cohort using the selected release version instead of always saying synthetic v1. End-to-end preflight remains pending until K2 publishes the v2 release; fitting and probability calibration were not run.
- Evidence — [Training queue](../ml/training/full_run.py) · [Report generator](../ml/modeling/development_report.py) · [Launcher](../scripts/train.sh).
- Related entries — R163–R164, Decision 130 and K4.

### R166 — Synthetic-v2 400,000-application release completed

- Date and phase — 2026-12-14, synthetic-v2 experiment, K2
- Step and plan reference — K2, § 17
- Kind — Final for the frozen K2 release
- Outcome — `./scripts/build_dataset.sh --dataset synthetic-v2` completed in 98.8 seconds and reported 400,000/400,000 applications generated and validated. The release contains 280,000 train, 30,000 validation selection, 30,000 validation calibration and 60,000 test applications; the manifest records SHA-256 `fa5f43d694a8f60c5e67782c925e3a21bd31fcc859a41ea8e25923eacec7d185`. Parquet files occupy about 419 MB in the local repository. The test target values remain unopened by K3.
- Evidence — [Dataset manifest](../data/synthetic/v2/manifest.json) · local build summary `.local/dataset-builds/synthetic-v2-20261214-010746/summary.json` · progress receipt `.local/dataset-builds/synthetic-v2-20261214-010746/progress.json`.
- Related entries — R163–R165, Decision 130 and K2.

### R167 — Synthetic-v2 dataset analysis accepted for K4

- Date and phase — 2026-12-14, synthetic-v2 experiment, K3
- Step and plan reference — K3, § 17
- Kind — Final for K3; test evaluation deliberately not performed
- Outcome — Executed the project-environment analysis notebook and saved the aggregate profile, written report and five PNG/SVG figures. Verified manifest-linked file hashes, Parquet schemas and row quotas across all partitions; checked candidate, vacancy and application IDs for duplicates and cross-partition overlap; confirmed match-stage timestamps do not post-date the prediction cutoff. The test partition was restricted to manifest sizes, file hashes, schemas, row counts and entity-isolation checks; no test features or labels were loaded. All six role families and both A/R12 classes have support in train and both validation folds. Positive rates in train are 81.3% for A and 81.0% for R12; `potential_P` equals 1.0 in 66.9% of train applications. This ceiling and the positive-class prevalence require prevalence-aware metrics and role-level diagnostics.
- Comparison — The K1 tabular pilot's single v1 reference seed versus three v2 seeds shows validation MAE of 0.194 vs 0.050 for P, 0.220 vs 0.089 for V, and 0.168 vs 0.088 for Q; ±0.10 coverage is 32.4% vs 82.4%, 28.0% vs 74.9%, and 33.3% vs 70.4%. Binary ROC-AUC is 0.596 vs 0.860 for A and 0.534 vs 0.837 for R12. These small, like-sized pilot cohorts provide directional evidence only, not a paired statistical comparison, final 400k-release result or real-world claim.
- Evidence — [Executed notebook](../notebooks/synthetic/synthetic-v2-analysis.ipynb) · [Analysis report](../reports/synthetic/v2/analysis/analysis.md) · [Aggregate profile](../reports/synthetic/v2/analysis/profile.json) · [Figures and index](../reports/index.md#synthetic-v2--анализ-выпущенного-датасета).
- Related entries — Decision 132 and K3.

### R168 — Dataset training now selects MPS or CPU from runtime availability

- Date and phase — 2026-12-14, synthetic-v2 experiment, K4 preparation
- Step and plan reference — K4, § 17
- Kind — Implementation and schedule verification; model fitting not started
- Outcome — The current project `.venv` runs on arm64 with an MPS-enabled PyTorch build but reports MPS unavailable. The training queue now selects CPU in that environment and retains MPS when available. The selected device is recorded in the training input receipt and shown in the log; the same device is passed to local E5 preparation, neural tasks and matching validation. Updated the schedule test; all three training-progress tests passed. No training task was started.
- Evidence — [Training queue](../ml/training/full_run.py) · [Training schedule tests](../tests/test_training_progress.py) · CLI help, Ruff and syntax checks.
- Related entries — Decision 131 and K4.

### R169 — Synthetic-v2 K4 input preflight completed

- Date and phase — 2026-12-14, synthetic-v2 experiment, K4 preparation
- Step and plan reference — K4, § 17
- Kind — Final for input preparation and schedule validation; model fitting remains pending
- Outcome — Ran `./scripts/train.sh --dataset synthetic-v2 --run-id synthetic-v2-full --check-only`. Verified the release-bound preprocessing manifest, five-stage training/validation matrices and local E5 resume-vector cache; the cache contains 101,512 resume vectors and 432 vacancy vectors. The preflight selected CPU because MPS is unavailable in this runtime and validated a schedule of 9 pipeline, 100 classical and 100 neural tasks (209 total). The command exited successfully. `--check-only` did not fit models or produce final model-quality results; run the training command separately when ready.
- Evidence — [Training queue and preflight](../ml/training/full_run.py) · local input manifests under `.local/d1/preprocessing-v2/`, `.local/d3/stage-data-v2/` and `.local/d3/e5-cache-v2/` (not tracked).
- Related entries — R166–R168, Decision 131 and K4.


### R170 — Synthetic-v2 full training completed

- Date and phase — 2026-12-15, synthetic-v2 experiment, K4
- Step and plan reference — K4, § 17
- Kind — Completed full model training and development comparison
- Outcome — The owner-run `./scripts/train.sh --dataset synthetic-v2 --run-id synthetic-v2-full` completed all 209/209 scheduled tasks on MPS. The run began 2026-12-14 03:10:53 MSK and reported 25 h 59 min 51 s active training. The immutable input receipt identifies `synthetic-v2`, its dataset manifest and feature artifacts; the run summary reports 100% completion and status `completed`. Development reports and task receipts are saved under `.local/d3/training-runs/synthetic-v2-full/` and `reports/models/training/synthetic-v2-full/`.
- Evidence — [D3 report index](../reports/models/training/synthetic-v2-full/index.md) · local run summary (ignored by Git)
- Related entries — R169, Decision 132 and K4.

### R171 — Synthetic-v2 candidate calibrated and evaluated once on held-out test

- Date and phase — 2026-12-15, synthetic-v2 experiment, K5
- Step and plan reference — K5, § 17
- Kind — Final frozen-candidate evaluation
- Outcome — The stage-specific candidate passed all configured release gates. Calibration and working thresholds were fitted using `validation_calibration` only; the held-out test was opened once after candidate freeze. The saved aggregate test cohorts contained 60,000 match, 58,682 screening, 14,487 assessment, 13,297 interview and 5,288 offer rows. Compared with the separate synthetic-v1 test report, unweighted five-stage mean errors decreased by 74.1% for P MAE, 59.2% for V MAE, 45.6% for Q MAE, 47.6% for R12 Brier and 35.2% for A Brier. Mean R12/A ROC-AUC increased by 26.0/21.9 percentage points. These are descriptive differences between independently generated versions and test cohorts, not paired significance claims or real-world hiring accuracy. Test threshold metrics were computed from the saved prediction archive using cutoffs selected on calibration data; raw test rows were not reopened.
- Evidence — [K5 evaluation report](../reports/synthetic/v2/models/evaluation.md) · [aggregate metrics](../reports/synthetic/v2/models/metrics.json) · [executed notebook](../notebooks/synthetic/synthetic-v2-model-evaluation.ipynb) · local frozen evaluation and prediction archive under `.local/d5/synthetic-v2-candidate/` (ignored by Git)
- Related entries — R170, Decision 132 and K5.

### R172 — Synthetic-v2 model packaged, accepted and activated

- Date and phase — 2026-12-15, synthetic-v2 experiment, K6
- Step and plan reference — K6 and release verification, § 17
- Kind — Completed local release acceptance
- Outcome — Registered the passing candidate as `synthetic-v2-20261215`, including the matching v2 vacancy cost/time model artifacts. Independent replay and the packaged macOS acceptance suite passed before activation. The package verifies offline forecasts, local explanations, paginated history, vacancy/candidate comparisons, PDF provenance, OCR/E5 processing, exports, backup/restore and runtime bundle integrity. `dist/PRISM-AI.app` now resolves to `dist/releases/synthetic-v2-20261215/PRISM-AI.app`; embedded model and bundle manifests agree.
- Evidence — [K6 plan record](DEVELOPMENT_PLAN.md) · [registered model manifest](../ml/artifacts/synthetic-v2-20261215/manifest.json) · local packaged acceptance logs under `.local/acceptance/synthetic-v2-k6/` (ignored by Git)
- Related entries — R171, Decisions 133–134 and K6.

### R173 — Post-acceptance visualization and integration backlog research

- Date and phase — 2026-12-15, post-acceptance product review
- Step and plan reference — § 18.1–18.2
- Kind — Product backlog research; no implementation started
- Outcome — Confirmed that Horilla is already supported by the optional F4 adapter. Frappe HR exposes recruitment records for Job Openings, Job Applicants, interviews and feedback through its REST API, so it is the strongest next HRMS compatibility candidate. Plane's REST API and webhooks manage projects/work items; it can be evaluated for internal recruiter tasks while excluding candidate names, contacts, resumes, interview notes and predictions. Plain is a B2B customer-support product, not a recruiting HRMS/ATS target. The backlog now asks for a data/code inventory of useful missing views (funnel conversion and time, stalled applications, skill evidence and market comparisons) and automated verification of their numbers; manual app inspection was removed. Other open-source ATS/HRMS candidates are to be compared by supported API, edition and mapping effort before coding connectors. Replaced the former system-boundaries paragraph in the plan with a categorized resource list, including Apache ECharts and the official OrangeHRM Starter API docs.
- Evidence — [§ 18.3 resource list](DEVELOPMENT_PLAN.md) · [F4 Horilla verification](./RESULTS.md#r074--horilla-250-selective-export-verified-against-the-local-server) · [Frappe API](https://docs.frappe.io/framework/user/en/api/rest) · [Frappe interviews](https://docs.frappe.io/hr/interview-management) · [Plane API](https://developers.plane.so/api-reference/introduction) · [Plane webhooks](https://developers.plane.so/dev-tools/intro-webhooks) · [Apache ECharts](https://echarts.apache.org/en/option.html) · [OrangeHRM Starter API](https://api-starter-orangehrm.readme.io/reference/get-started)
- Related entries — Decision 135 and § 18.

### R174 — Recruiter visualization audit completed

- Date and phase — 2026-12-15, post-acceptance product work, § 18.1.1
- Step and plan reference — § 18.1.1, inventory existing views and missing recruiter questions
- Kind — Code/data-contract audit; no manual app inspection
- Outcome — Mapped the funnel, completed-stage duration, vacancy comparison, skill evidence, market snapshot and candidate-source questions to their existing API fields and views. Confirmed the concrete missing view is current open-stage age with last transition date; the existing stage-duration report only covers completed intervals. Deferred a source-quality chart because the model does not define one common outcome denominator across sources and stages.
- Evidence — [Visualization audit](../reports/product/visualization-audit.md) · [Analytics API](../services/api/analytics.py) · [Analytics page](../apps/desktop/src/Analytics.tsx) · [Market page](../apps/desktop/src/Market.tsx)
- Related entries — § 18.1.1–18.1.2

### R175 — Current-stage age visualization implemented and verified

- Date and phase — 2026-12-15, post-acceptance product work, § 18.1.2–18.1.3
- Step and plan reference — § 18.1.2–18.1.3, stage-duration view and automated contract checks
- Kind — API, data contract, desktop chart and focused synthetic verification
- Outcome — The existing stage-duration report now returns separate `Текущие заявки` series for active nonterminal applications. Each item reports elapsed fractional days from its latest available transition and its timestamp in the configured company timezone. Completed intervals remain in their existing series. The chart sorts current entries by age, shows the 20 oldest, displays the last-action timestamp, and opens the selected application. The isolated API fixture verified period/vacancy/stage/source filters, the calculated age and timestamp, and CSV export of the selected group. A deterministic calculation fixture verified current-vs-completed separation and exclusion of terminal applications from the open list.
- Checks — `pytest -q tests/test_local_analytics.py` (4 passed); Ruff; desktop TypeScript typecheck; ESLint; Prettier; generated OpenAPI TypeScript contract. Existing SwigPy deprecation warnings were emitted by the environment.
- Evidence — [Analytics implementation](../services/api/analytics.py) · [Desktop visualization](../apps/desktop/src/Analytics.tsx) · [OpenAPI contract](../packages/contracts/openapi.yaml) · [Focused tests](../tests/test_local_analytics.py) · [Audit map](../reports/product/visualization-audit.md)
- Limitations — Only the 20 longest active records are charted for readability; the table identifies the subset and the complete API series remains available for export. The age begins at the latest recorded stage transition, not at any unlogged contact. Automated native keyboard behavior is provided by the chart's focusable data table and action buttons; no manual app session was performed.
- Related entries — [R174](#r174--recruiter-visualization-audit-completed), Decision 136 and § 18.1.2–18.1.3

### R175 — Current-stage age visualization implemented; focused checks passed

- Date and phase — 2026-12-15, post-acceptance product work, § 18.1.2–18.1.3
- Step and plan reference — § 18.1.2–18.1.3, stage-duration view and automated contract checks
- Kind — API, data contract, desktop chart and focused synthetic verification
- Outcome — The existing stage-duration report now returns separate `Текущие заявки` series for active nonterminal applications. Each item reports elapsed fractional days from its latest available transition and its timestamp in the configured company timezone. Completed intervals remain in their existing series. The chart sorts current entries by age, shows the 20 oldest, displays the last-action timestamp, and opens the selected application. The isolated API fixture verified period/vacancy/stage/source filters, the calculated age and timestamp, and CSV export of the selected group. A deterministic calculation fixture verified current-vs-completed separation and exclusion of terminal applications from the open list.
- Checks — `pytest -q tests/test_local_analytics.py` (4 passed); Ruff; desktop TypeScript typecheck; ESLint; Prettier; generated OpenAPI TypeScript contract. The repository-wide `scripts/check.sh` did not pass: it stopped at pre-existing import-order/unused-import findings in two synthetic-v2 notebook cells; no notebook was changed. Existing SwigPy deprecation warnings were emitted by the environment.
- Evidence — [Analytics implementation](../services/api/analytics.py) · [Desktop visualization](../apps/desktop/src/Analytics.tsx) · [OpenAPI contract](../packages/contracts/openapi.yaml) · [Focused tests](../tests/test_local_analytics.py) · [Audit map](../reports/product/visualization-audit.md)
- Limitations — Only the 20 longest active records are charted for readability; the table identifies the subset and the complete API series remains available for export. The age begins at the latest recorded stage transition, not at any unlogged contact. The focused tests cover the selected CSV path; broader empty/small/large/unknown/PDF/PNG and keyboard-path checks remain open under § 18.1.3. No manual app session was performed.
- Related entries — [R174](#r174--recruiter-visualization-audit-completed), Decision 136 and § 18.1.2–18.1.3

### R176 — Open-source ATS and HRMS options compared

- Date and phase — 2026-12-15, post-acceptance integration work, § 18.2.5
- Step and plan reference — § 18.2.5, compare supported systems before choosing connectors
- Kind — Current official-documentation review and shortlist; no compatibility claim from docs alone
- Outcome — Compared Horilla, Frappe HR, Plane, OpenCATS, Odoo Recruitment and OrangeHRM Starter using deployment/edition, documented API, record coverage, authentication/permissions and maintenance constraints. Horilla remains the only ATS/HRMS option with a local live synthetic integration spike already completed. Frappe HR is promising but its generic REST CRUD API leaves required fields, workflow gates and permissions deployment-specific. Plane is suitable only for generic recruiter actions with no candidate data. OpenCATS lacks a documented supported record API in the reviewed current docs. Odoo external API use depends on Custom pricing and its legacy RPC APIs are transitioning. OrangeHRM Starter API v2 is documented for 5.5+, but a local mapping spike is not done.
- Evidence — [Compatibility matrix](../reports/product/integration-compatibility.md) · [Frappe API v2](https://docs.frappe.io/framework/user/en/guides/integration/rest_api) · [Plane upsert](https://developers.plane.so/api-reference/v2/work-items/upsert-work-item) · [OpenCATS docs](https://www.opencats.org/doc_index/) · [Odoo API terms](https://www.odoo.com/documentation/19.0/developer/reference/external_rpc_api.html) · [OrangeHRM API](https://api-starter-orangehrm.readme.io/reference/get-started)
- Limitations — Current docs and product pages do not replace a version-pinned local API contract test. Frappe's required local synthetic spike remains blocked by the absent Docker daemon; OrangeHRM was not selected for an adapter.
- Related entries — R074, § 18.2.2–18.2.5

### R177 — Horilla adapter and synthetic contract rechecked

- Date and phase — 2026-12-15, post-acceptance integration work, § 18.2.1
- Step and plan reference — § 18.2.1, preserve the supported Horilla contract and regression tests
- Kind — Existing adapter version/fixture review and regression test
- Outcome — Confirmed the adapter is pinned to Horilla 2.5.0 / `df40aa19035f2ced2b136be5d32ce0526496f0d7` in the earlier local live result. Existing synthetic tests cover target-bound Keychain credentials, permission denial, preview digest invalidation, explicit candidate/PDF selection, selective export, duplicate request key, recovery after ambiguous remote write, partial failure reporting and file fallback. The focused Horilla suite passed in this pass.
- Checks — `pytest -q tests/test_horilla_export.py`; synthetic SQLite fixture only; no new remote data sent.
- Evidence — [Horilla tests](../tests/test_horilla_export.py) · [R074 local live verification](#r074--horilla-250-selective-export-verified-against-the-local-server) · [provider adapter](../services/api/integrations/horilla_provider.py)
- Related entries — Decision 069 and § 18.2.1, 18.2.6

### R178 — Plane work-item link implemented with privacy-safe upsert

- Date and phase — 2026-12-15, post-acceptance product work, § 18.2.4 and § 18.2.6
- Step and plan reference — § 18.2.4, explicit Plane recruiter-task linking; § 18.2.6, isolated connector contract
- Kind — Optional settings, macOS Keychain, local API adapter, Tauri bridge, selected-card UI and mocked Plane v2 contract
- Outcome — Added an optional Plane API base URL/workspace/project configuration and a target-bound Keychain key. The application card lets the user select one of three generic recruiter actions and an optional due date. The API validates an active local application and calls documented Plane v2 work-item upsert using the stable external ID `{application_uuid}:{task_kind}`. It saves the returned identifier/state/link locally and displays them on that application's card. Repeated calls update the same external item. Plane receives only a generic action label, optional due date and opaque application reference; it never receives candidate name, contacts, resume, vacancy title, notes, scores, assessments or model output. No automatic or bidirectional status sync is implemented.
- Checks — `pytest -q tests/test_plane_integration.py` (1 passed); Horilla and analytics regression group (5 passed); Ruff, OpenAPI generation/check, desktop TypeScript typecheck, ESLint, Prettier and `cargo fmt --all -- --check` passed. The Plane fixture checked target-bound auth, GET project connection, create/update response status, stable external ID, cached link/state, PII-free payload, 403, 429 with Retry-After, timeout, and safe captured logs. No live Plane account or external request was used.
- Evidence — [Plane adapter](../services/api/integrations/plane.py) · [Plane integration test](../tests/test_plane_integration.py) · [Settings and Keychain boundary](../apps/desktop/src/Settings.tsx) · [Application-card action](../apps/desktop/src/Applications.tsx) · [Plane v2 upsert docs](https://developers.plane.so/api-reference/v2/work-items/upsert-work-item)
- Limitations — User must configure a Plane API key with project-read access for the connection probe and `projects.work_items:write` for the upsert, plus matching workspace/project IDs. Displayed state is the most recently returned state; automatic webhooks/polling are not enabled. A live Plane tenant was not available for end-to-end acceptance.
- Related entries — R176–R177, Decision 137 and § 18.2.4–18.2.6

### R179 — Frappe HR local compatibility preflight initially blocked

- Date and phase — 2026-12-15, post-acceptance product work, § 18.2.2
- Step and plan reference — § 18.2.2, install a pinned local Frappe HR version and check required DocTypes/permissions using synthetic records
- Kind — Environment preflight; later superseded by R183
- Outcome — At this checkpoint Docker CLI 29.6.1 was present but no daemon was available on the configured socket, so no server/API acceptance was performed then. The documented API and DocType model were reviewed only; no write/permission claim was made at that time. A later local Docker runtime became available and the acceptance was completed in R183.
- Action — Historical preflight retained for traceability; § 18.2.2 is now closed based on R183. This record does not describe the current environment status.
- Evidence — [Integration compatibility report](../reports/product/integration-compatibility.md) · [Frappe API v2 docs](https://docs.frappe.io/framework/user/en/guides/integration/rest_api) · `docker info` · `docker context ls` · `df -h .`
- Related entries — R176 and § 18.2.2–18.2.3

### R180 — Frappe HR exporter remains deferred; Horilla remains the accepted ATS export

- Date and phase — 2026-12-15, post-acceptance product work, § 18.2.3
- Step and plan reference — § 18.2.3, determine whether an optional manual Frappe exporter is needed
- Kind — Scope decision; no Frappe adapter implemented
- Outcome — Defer the optional second ATS exporter. Horilla already provides a verified selective one-way export with explicit preview and consent plus a local file-export fallback. Frappe's local compatibility was subsequently verified in R183, but the owner need does not require a second ATS export path. Frappe remains unaccepted as a PRISM-AI destination; no Employee creation, candidate sync, or bidirectional sync is implemented.
- Reason — The Frappe spike is now complete, but implementing an unused second exporter adds configuration, mapping and maintenance burden without closing a required workflow. Keep it deferred until a concrete owner request.
- Evidence — [R074 Horilla live synthetic export](#r074--horilla-250-selective-export-verified-against-the-local-server) · [R176 compatibility table](#r176--open-source-ats-and-hrms-options-compared) · [R183 local Frappe API spike](#r183--frappe-hr-v15-local-synthetic-api-compatibility-verified)
- Related entries — Decision 137 and § 18.2.2–18.2.6

### R181 — Current-stage visualization edge cases covered by automated checks

- Date and phase — 2026-12-15, post-acceptance product work, § 18.1.3
- Step and plan reference — § 18.1.3, verify visualization calculations, filters, exports and keyboard affordances
- Kind — Deterministic analytics fixtures, export contract and static accessibility contract
- Outcome — Added explicit checks for a zero-day active stage and an active application with no recorded transition; the latter is omitted instead of being assigned a fabricated zero. The API fixture covers empty, one-record and 31-record cohorts, the records denominator, vacancy/stage/source filters, source application ID and selected current-stage CSV/PNG/PDF export. The component contract confirms that exact values are available in a labelled focusable region and row drill-down uses a native keyboard-operable button.
- Checks — Focused analytics/accessibility tests: 5 passed. Full Python suite: 139 passed. Ruff check/format for changed Python files; `npm run contracts:check`, `npm run lint`, `npm run format:check`, and `cargo fmt --all -- --check` passed. `cargo clippy --locked --workspace --all-targets -- -D warnings` could not resolve crates.io because network DNS is unavailable. SwigPy deprecation warnings remain environmental.
- Evidence — [Analytics fixtures](../tests/test_local_analytics.py) · [Keyboard contract](../tests/test_visualization_accessibility.py) · [Comparison chart](../apps/desktop/src/ComparisonChart.tsx) · [§ 18.1.3 checklist](./DEVELOPMENT_PLAN.md)
- Limitations — PNG/PDF checks validate successful response and file signature, while the CSV checks selected series content and source ID; no raster or PDF pixel-level visual comparison was performed. Keyboard behavior is verified through its semantic source contract, not an interactive browser session. No manual application review was performed.
- Related entries — R174–R175, Decision 136 and § 18.1.3

### R182 — Full regression suite completed after closing the visualization checks

- Date and phase — 2026-12-15, post-acceptance product work, § 18.1.3 regression pass
- Step and plan reference — § 18.1.3 and regression follow-up for § 18.2.4/18.2.6
- Kind — Full Python regression suite and contract corrections
- Outcome — The first full-suite pass exposed two integration declaration gaps and a test-output path bug. Added the Plane task command to the main-window permission manifest, explicitly classified its stable-key upsert as idempotent in the API contract test, and made the dataset builder's reproduction command preserve absolute output paths when tests build outside the repository. The corrected full Python suite passed all 139 tests.
- Checks — `./.venv/bin/python -m pytest -q` (139 passed); scoped Ruff check/format; `npm run contracts:check`; `npm run lint`; `npm run format:check`; `cargo fmt --all -- --check`; `scripts/check_env.sh`. Cargo Clippy remained blocked by unavailable crates.io DNS; its failed attempt did not modify dependencies or lockfiles.
- Evidence — [API contract test](../tests/test_api_contract.py) · [Tauri command manifest](../apps/desktop/src-tauri/build.rs) · [Main-window capability](../apps/desktop/src-tauri/capabilities/default.json) · [Dataset build command receipt](../ml/data_generation/build_dataset.py)
- Related entries — R178, R181, Decision 137 and § 18.2.4/18.2.6

### R183 — Frappe HR v15 local synthetic API compatibility verified

- Date and phase — 2026-12-15, post-acceptance integration work, § 18.2.2
- Step and plan reference — § 18.2.2, pin a local HRMS release and verify recruitment DocTypes, permissions, transitions and attachments through its supported API
- Kind — Local API compatibility spike using synthetic-only records
- Outcome — Ran the official Frappe Docker stack in `.local/integrations/frappe-hr/` and verified REST API v2 metadata/list/create/update/submit/upload flows against Frappe 15.130.1, ERPNext 15.128.0 and HRMS 15.64.12 (HRMS image digest `sha256:d6f763e98553d7d8c2e046aeb3b383be71502a5b6b892b4bed2f7276f8107ed8`; `frappe_docker` revision `5c39c58db29128e1a0029d0d92dd858cd23f1c67`). Synthetic records covered Job Opening, Job Applicant, Interview, Interview Feedback and Job Offer. Required fields, status values, roles, submit rules and IDs are in the local `compatibility-evidence.json` and the tracked [compatibility report](../reports/product/integration-compatibility.md).
- Permission and workflow findings — HR User could create/open a Job Opening, create and transition a Job Applicant, create/update an Interview, and create/submit a Job Offer for an accepted applicant. The assigned Interviewer could create and submit Interview Feedback; HR User creation was denied with 403. Feedback submission before the scheduled day was denied. In this pinned release, `Interview` uses `interview_round`, and `scheduled_on` is set-once. A private synthetic resume upload created a File record; the returned private URL then had to be PATCHed into `Job Applicant.resume_attachment` for field readback. The effective max upload size falls back to 10 MiB when the site setting is zero/unset; oversized uploads were not tested.
- Environment and scope — The HRMS image is amd64 and ran under Docker Desktop emulation on Apple Silicon. The DB uses the Docker-managed Linux case-sensitive volume `prism-frappe-hr-db-case-sensitive`; a macOS APFS bind mount selected incompatible MariaDB case behavior during site setup. Site files, configuration and logs remain under ignored `.local/integrations/frappe-hr/`. Synthetic DocTypes were accessed through REST v2; a direct DB query was used only to inspect MariaDB's case-sensitivity setting, not recruitment records. Tokens and `.env` remain ignored. The services were stopped without deleting data. This proves the pinned local API contract only; it does not implement or accept a Frappe adapter or establish compatibility with other versions/configurations.
- Checks — Metadata and endpoint results were inspected for each required DocType; HR User and Interviewer permission boundaries and workflow constraints were exercised using synthetic `.invalid` identities. No live or personal candidate data was used. The server was not manually inspected through the PRISM-AI desktop application.
- Evidence — [Local compatibility report](../reports/product/integration-compatibility.md) · [Local evidence JSON](../.local/integrations/frappe-hr/compatibility-evidence.json) (ignored, owner-local) · [Frappe REST API v2](https://docs.frappe.io/framework/user/en/guides/integration/rest_api) · [Job Opening](https://docs.frappe.io/hr/job-opening) · [Job Applicant](https://docs.frappe.io/hr/job-applicant) · [Interview management](https://docs.frappe.io/hr/interview-management) · [Interview Feedback](https://docs.frappe.io/hr/interview-feedback) · [Job Offer](https://docs.frappe.io/hr/job-offer)
- Related entries — R179 (initial preflight), R180 (exporter deferred), Decision 139 and § 18.2.2–18.2.6

### R184 — Architecture and workflow diagrams added

- Date and phase — 2026-12-15, architecture documentation
- Step and plan reference — § 19, create detailed diagrams for system, app, data, models and integrations
- Kind — Documentation-only architecture and workflow mapping
- Outcome — Added a flat `docs/diagrams/` collection with 16 Markdown files, each containing its own Mermaid diagram. Topics include the system overview, repository structure, Tauri/API runtime, recruiter workflow, research-source lineage, synthetic-v2 construction, model selection and validation, FT-Transformer heads, prediction/explanation path, market snapshots, Horilla/Plane/Frappe boundaries, privacy/backup, analytics, macOS release and resume matching. The index links all topic diagrams.
- Verification — Confirmed all 16 files contain a Mermaid code block and a closing fence; checked every relative Markdown link in the index and the plan reference resolves. `git diff --check` passed. Diagrams were reviewed against `ARCHITECTURE.md`, `LOCAL_API_CONTRACT.md`, `DATASETS.md`, `RECRUITMENT_WORKFLOW.md`, the v2 model manifest, implementation code and the integration compatibility report. No application code or generated model artifacts were changed.
- Limitations — Mermaid diagrams are explanatory views of current contracts, not executable specifications. The diagrams distinguish tested Frappe API compatibility from an absent PRISM-AI connector and distinguish simulated dataset outcomes from company observations.
- Evidence — [Diagram index](./diagrams/00-index.md) · [Architecture reference](./ARCHITECTURE.md) · [Synthetic-v2 evaluation](../reports/synthetic/v2/models/evaluation.md) · [Integration compatibility](../reports/product/integration-compatibility.md)
- Related entries — Decision 140 and § 19

### R185 — Management-oriented dissertation diagrams added

- Date and phase — 2026-12-15, dissertation-support documentation
- Step and plan reference — § 20, explain how the technical artifact fits the recruitment-management study
- Kind — Management and implementation diagrams; no company facts added
- Outcome — Added eight flat Markdown diagrams covering strategy diagnosis (PESTEL/COPS/Ishikawa/SWOT/TOWS), stakeholders and influence, RACI/accountability, a Lewin-style change sequence, recruitment goals and HR-KPIs, a cause-analysis template, the thesis evidence chain, and a conditional implementation roadmap. The index and § 20 checklist now link these additions.
- Verification — Every new file contains a Mermaid block, local Markdown references resolve, and `git diff --check` passes. The diagrams explicitly label unverified company roles, causes, baselines, and rollout steps as templates/proposals. The KPI tree separates model quality from actual organizational effect.
- Limitations — The diagrams are research scaffolds; they do not establish ООО «Термоцентр»'s current process, stakeholder positions, causal factors, baseline values, or approval to implement the proposal.
- Evidence — [Diagram index](./diagrams/00-index.md) · [Dissertation reminder](../dissertation/DISSERTATION_REMINDER.md) · [Synthetic-v2 model limits](../reports/synthetic/v2/models/evaluation.md)
- Related entries — Decision 141 and § 20

### R186 — Root command reference and repository map added

- Date and phase — 2026-12-15, repository usability
- Step and plan reference — Root-level navigation and command discovery
- Kind — Documentation-only repository aids
- Outcome — Added `COMMANDS.md` with setup, launch, analysis, dataset generation, model training, verification, and packaging commands, including a warning to use new dataset paths and training run IDs. Added `PROJECT_MAP.md` describing the repository's main folders and linking into the detailed docs. No dependency source was duplicated and the root README was not modified.
- Verification — Checked the referenced commands and options against the scripts and setup guide; checked relative links and `git diff --check`.
- Evidence — [Command reference](../COMMANDS.md) · [Repository map](../PROJECT_MAP.md) · [Setup guide](./SETUP.md) · [Pinned Python dependencies](../pyproject.toml) · [Pinned JavaScript dependencies](../package.json) · [Pinned Rust dependencies](../Cargo.toml)
- Related entries — Decision 142

### R187 — Dissertation materials separated from project documentation

- Date and phase — 2026-12-15, repository organization
- Step and plan reference — Keep thesis working files separate from PRISM-AI implementation documentation
- Kind — Documentation move and link updates
- Outcome — Moved `DISSERTATION_REMINDER.md` into the root `dissertation/` folder. Updated project docs, diagram references, and the repository map; the reminder's links back to the development plan now resolve from its new location. The folder is reserved for thesis-only materials, including future Word drafts and figures. The root README was not changed.
- Verification — Checked all repository references to the moved file and validated their relative paths; `git diff --check` passed.
- Evidence — [Dissertation folder](../dissertation/) · [Project documentation index](./README.md) · [Repository map](../PROJECT_MAP.md)
- Related entries — Decision 143

### R188 — Dataset version and size references reconciled

- Date and phase — 2026-12-26, dissertation and release-record consistency review
- Step and plan reference — § 5.3, § 17, K2–K6, and dissertation dataset reporting
- Kind — Documentation consistency correction
- Outcome — Clarified that the original `synthetic-v1` release contains 200,000 applications and the later `synthetic-v2` release contains 400,000 applications split into 280,000 train, 30,000 validation selection, 30,000 validation calibration, and 60,000 test. Updated the dissertation reminder and release acceptance summary while preserving the historical C-stage plan and its v1 results.
- Verification — Cross-checked the split against the v2 build receipt in R166, the v2 manifest and the held-out evaluation report; checked the updated Markdown links and `git diff --check`. No application code, dataset, model artifact, or root README was changed.
- Limitation — The v2 model evaluation is a synthetic-scenario result and does not establish predictive quality on real applicants or hiring outcomes.
- Related entries — Decision 144, R166, R167, R170 and § 17

### R189 — Thesis volume, structure and appendix guidance added

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation reminder, § 8, thesis writing map
- Kind — Dissertation planning guidance
- Outcome — Added the supervisor-provided planning target of about 100–120 pages for the main text, with approximate guidance of 30 pages for Chapter 1 and 20–30 pages for Chapter 2. Clarified that Chapter 3 should use the remaining space to connect the diagnosed management problem to a justified solution, and that appendices may follow the main text and references under university rules.
- Verification — Confirmed the guidance appears in the dissertation writing map, keeps the existing introduction / three chapters / conclusion structure, and distinguishes proposed effects from observed company outcomes. `git diff --check` passed. No root README or application code was changed.
- Limitation — The page count and chapter allocations are planning estimates from the supervisor's advice, not verified university formatting requirements; the institution's current methodology takes precedence.
- Related entries — Decision 145 and the dissertation reminder

### R190 — Supervisor implementation and financial guidance added

- Date and phase — 2026-12-26, dissertation implementation and business-case planning
- Step and plan reference — Dissertation reminder, § 3.1, § 3.3, and § 9
- Kind — Dissertation planning update and coverage review
- Outcome — Added a proposed four-stage implementation plan within three quarters and less than one year, including preparation, process setup/training, limited pilot/adjustment, and outcome review/scale-up decision. Reframed the financial section around one-time and recurring cost structure plus a cautious scenario estimate of effectiveness. NPV/ЧДД, IRR and payback are no longer required by default; the reminder asks the owner to confirm the recorded “МПВ” acronym with the supervisor before final use.
- Coverage review — Risk assessment, probability/impact, owners and mitigation were already listed. Legal treatment was already covered across personal-data purpose/basis, candidate rights, minimization, retention/deletion, localization/security, cloud transfer, discrimination, human review, datasets and API terms, and current-law checks. Relevant coursework and management disciplines were already listed. Diagrams already included Ishikawa, PESTEL, COPS, SWOT, Pareto where data support it, recruitment process maps, stakeholder/power-interest, RACI, Lewin forces, Gantt/WBS, risk matrix, financial scenarios and model/data charts. This update adds the missing implementation-duration constraint and aligns the finance wording with the supervisor's direction.
- Verification — Checked the edited guidance against the existing chapter-three plan, risk/legal reminders and diagram list; `git diff --check` passed. No application code or root README was changed.
- Limitation — “МПВ” is retained as recorded because its expansion is unclear; confirm it with the supervisor before using the abbreviation in the thesis.
- Related entries — Decision 146 and the dissertation reminder

### R191 — Financial estimation scope simplified

- Date and phase — 2026-12-26, dissertation business-case clarification
- Step and plan reference — Dissertation reminder, § 3, § 3.1, and § 3.3
- Kind — Dissertation planning clarification
- Outcome — Removed the unexplained “МПВ” acronym. Reframed the financial work as a concise cost structure plus simple, transparent scenario estimates of approximate efficiency. Added a possible time-savings calculation and requires labeling sourced figures, estimates and assumptions. Deep NPV/ЧДД, IRR, discounted cash flow and payback calculations are not expected unless separately required.
- Verification — Checked that the corporate-finance and Chapter 3 guidance now agree and still distinguish scenario estimates from actual company savings; `git diff --check` passed. No application code or root README was changed.
- Limitation — Scenario estimates are only as reliable as their inputs and must not be stated as measured organizational outcomes without actual implementation data.
- Related entries — Decision 147 and the dissertation reminder

### R192 — Root plain-text command sheet added

- Date and phase — 2026-12-26, repository usability
- Step and plan reference — Root-level command discoverability
- Kind — Concise command reference
- Outcome — Added root `COMMANDS.txt` with setup, Python environment activation/deactivation, development and packaged app launch, app stop, basic checks, notebook start, and the dataset-build/training commands. Marked the latter as long research runs and noted that they are not needed for ordinary app use.
- Verification — Cross-checked every command against `COMMANDS.md`, `docs/SETUP.md` and the current script paths; `git diff --check` passed. No credentials or root README content were added or changed.
- Related entries — Decision 148 and [`COMMANDS.txt`](../COMMANDS.txt)

### R193 — Official GUAP thesis resources added

- Date and phase — 2026-12-26, dissertation formatting resources
- Step and plan reference — Dissertation reminder, opening reference section
- Kind — Official formatting links and applicability note
- Outcome — Added the GUAP study-documentation index, the master's title/assignment DOCX, the 2023 GUAP RDO 3.160 regulation, supervisor-review and reviewer forms, GUAP-linked GOST 7.32-2017 / GOST R 2.105-2019 / GOST R 7.0.100-2018 resources, and the bibliography example. Added a note to check the current programme GIA for additional requirements and not substitute PhD/doctoral dissertation formatting rules for a master's VКР.
- Verification — Confirmed the official GUAP page labels the master's VКР forms separately from course-work templates, and RDO 3.160 identifies the master's title form as Appendix V.4 and task form as Appendix G.4. Checked the linked destinations and `git diff --check`. No root README or application files were changed.
- Limitation — The template and regulation are official GUAP-wide resources; the student's programme GIA may impose additional details and should be checked before final submission.
- Related entries — Decision 149 and the dissertation reminder

### R194 — Presentation guidance and volume reconciliation added

- Date and phase — 2026-12-26, dissertation defense preparation
- Step and plan reference — Dissertation reminder, official GUAP references and § 8 thesis volume planning
- Kind — Official presentation reference and requirement reconciliation
- Outcome — Added the official GUAP 16:9 PowerPoint template link and summarized the master's defense slide guidance from RDO 3.160: title slide fields, problem/relevance, methods and results, conclusion/contribution, slide numbering, consistent readable design, concise text, and optional printed copies. Added the general 10-minute VКРМ report recommendation and directed the owner to check exact slide structure/time in the programme GIA. Reconciled the supervisor's 100–120-page target with RDO 3.160's 70–110 A4 sheet recommendation (excluding references and appendices): 100–110 is the overlap; 111–120 requires confirmation.
- Verification — Checked claims against the current GUAP brand page and the 2023 RDO 3.160 presentation guidance (§ 6), report timing (§ 9.4), and volume clause (§ 5.9); `git diff --check` passed. No root README or application code changed.
- Limitation — The branded deck is a GUAP presentation template, not evidence that the exact visual template is mandatory for this programme. Programme GIA may specify different slide composition, duration, or page volume.
- Related entries — Decision 150 and the dissertation reminder

### R195 — Page-planned dissertation contents draft added

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation reminder and GUAP RDO 3.160
- Kind — Thesis contents and provisional pagination
- Outcome — Added `dissertation/TABLE_OF_CONTENTS_DRAFT.md` with a detailed hierarchy for preliminary pages, introduction, three management-focused chapters, conclusion, sources and appendices. The main text is budgeted across pages 7–116 (110 pages); references begin on page 117 and Appendix A begins on page 125. Topics include strategy/HR, company and labor-market diagnosis, Ishikawa/SWOT, source and synthetic-dataset analysis, models, proposed process, four-stage implementation, stakeholders, risks, legal safeguards, costs, scenario effectiveness and HR-KPIs.
- Verification — Checked chapter sequencing and page-start consistency against the dissertation reminder, approved project scope and GUAP RDO 3.160 structure/volume guidance; `git diff --check` passed. Marked pagination as provisional and the 111–120 main-text range as requiring GIA/supervisor confirmation.
- Limitation — This is a planning draft, not a formally approved contents page; final headings, page numbers and required front matter must follow the current programme GIA and supervisor-approved assignment.
- Related entries — Decision 151 and [`TABLE_OF_CONTENTS_DRAFT.md`](../dissertation/TABLE_OF_CONTENTS_DRAFT.md)


### R196 — Dissertation contents file simplified

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation contents draft
- Kind — Focused document edit
- Outcome — Removed the introductory caveats and links, plus the trailing limitations section. The dissertation file now contains only the contents and the planned content of its sections.
- Verification — Confirmed the document has no explanatory preamble and no sections after “Планируемое содержание разделов”; `git diff --check` passed.
- Limitation — The provisional page numbers remain in the contents as requested.
- Related entries — Decision 152 and [`TABLE_OF_CONTENTS_DRAFT.md`](../dissertation/TABLE_OF_CONTENTS_DRAFT.md)


### R197 — Own-publication citation reminder added

- Date and phase — 2026-12-26, dissertation writing guidance
- Step and plan reference — Dissertation reminder, source use
- Kind — Checklist addition
- Outcome — Added a brief item to include and cite relevant own articles, presentations, or previously published work when used in the dissertation.
- Verification — Confirmed the item is in the evidence/source guidance section; `git diff --check` passed.
- Limitation — Applicable works still need to be formatted according to the current GUAP programme requirements.
- Related entries — Decision 153 and [`DISSERTATION_REMINDER.md`](../dissertation/DISSERTATION_REMINDER.md)


### R198 — Own-work citation reminder made direct

- Date and phase — 2026-12-26, dissertation writing guidance
- Step and plan reference — Dissertation reminder, source use
- Kind — Wording clarification
- Outcome — Replaced conditional language with a direct reminder to use the author's own articles and works, cite them in the relevant text, and include them in the bibliography.
- Verification — Confirmed the reminder is unconditional and `git diff --check` passed.
- Related entries — Decision 154 and [`DISSERTATION_REMINDER.md`](../dissertation/DISSERTATION_REMINDER.md)


### R199 — Synthetic-v2 factor analysis added

- Date and phase — 2026-12-26, model interpretation
- Step and plan reference — Synthetic-v2 K3/K5 analysis outputs
- Kind — Frozen-model interpretability and factor plots
- Outcome — Added `ml/modeling/factor_analysis.py`, a factor-analysis notebook, JSON aggregates, a Markdown report and two PNG/SVG figures. Frozen D4 Q explanations were matched by weight checksum to the registered `synthetic-v2-20261215` release and summarized across all five stages. Pairwise-complete Spearman associations of match-stage training features with generated potential Q were calculated for all six role families using the cached D3 stage data. No model training or tuning was run. An exploratory attempt to build role-level SHAP from fresh embeddings was stopped when it found 9,138 uncached resume documents; the final report therefore uses stored D4 SHAP summaries and cached D3 feature snapshots, and produced no new embeddings.
- Findings — `qualification_score` has the largest mean absolute SHAP contribution to Q in each stage; `match_score` and `skill_score` show the strongest positive univariate associations with Q across role families. Generator evidence settings use skill 0.55, experience 0.30, and qualification 0.15. The report calls out that these are different quantities and not causal effects.
- Verification — Ran `./.venv/bin/python -m ml.modeling.factor_analysis` successfully; validated the notebook structure and `git diff --check`.
- Limitation — Global SHAP uses 128 validation-calibration examples per stage. Role-family correlations are univariate synthetic-train associations; neither supports real-company claims.
- Related entries — Decision 155, [`factor-analysis.md`](../reports/synthetic/v2/models/factor-analysis/factor-analysis.md), and [`synthetic-v2-factor-analysis.ipynb`](../notebooks/synthetic/synthetic-v2-factor-analysis.ipynb)


### R200 — Presentation visual pack created

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, 7–10 minute dissertation defense
- Kind — Presentation figures and animations
- Outcome — Added a root-level `presentation/` folder with still visuals for the project cover, human-in-the-loop workflow, synthetic-v2 dataset and split, training curves for the selected model across five stages, validation comparison of all model families, frozen-model test metrics, factor patterns and a proposed implementation roadmap. Added two GIFs: an actual match-stage learning curve and a conceptual recruitment workflow. PNG and SVG versions are available for generated charts, with the application logo as a separate PNG.
- Verification — Rebuilt the pack with `MPLCONFIGDIR=.local/matplotlib .venv/bin/python presentation_scripts/build_presentation_assets.py`, inspected representative PNG and GIF frames, and confirmed the generator reads the stored reports and epoch records without training models.
- Limitation — All model and dataset results shown are synthetic-scenario evidence. The validation family comparison uses Q MAE as one shared metric; final test values are shown separately for the selected frozen model.
- Related entries — Decision 156, [`presentation/README.md`](../presentation/README.md), and [`build_presentation_assets.py`](../presentation_scripts/build_presentation_assets.py)


### R201 — Additional animations and GUAP-palette icons

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, explanatory and decorative visuals
- Kind — Animated charts, management-process visuals and section icons
- Outcome — Added eight explanatory GIFs for synthetic dataset splitting, validation model-family comparison, final test results, model factor importance, the human-resources lifecycle, risk controls, cost-effectiveness logic, and the four-stage implementation roadmap. Added 14 matching section icons as PNG/SVG files and short draw-on GIFs, plus a contact sheet. The icon artwork follows the official GUAP blue `#005AAA` to purple `#AB3A8D` gradient, with red `#E4003A` accents and a consistent rounded line style. Added a presentation README note with the official brand guide sources and regeneration command.
- Verification — Ran `MPLCONFIGDIR=.local/matplotlib .venv/bin/python presentation_scripts/build_extended_presentation_assets.py`; parsed all 22 SVGs, verified all PNG and GIF files, and reviewed the icon contact sheet and representative final animation frames. No model training was run.
- Limitation — Performance animations use synthetic-v2 experiment data. Risk and finance animations show illustrative structures without assigning unobserved probabilities, budgets or savings.
- Related entries — Decision 157, [`presentation/README.md`](../presentation/README.md), and [`build_extended_presentation_assets.py`](../presentation_scripts/build_extended_presentation_assets.py)

### R202 — Light-background presentation variants added

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, light slide compatibility
- Kind — Static figures and explanatory animations
- Outcome — Added light counterparts for all eight static presentation visuals as PNG and SVG, and for all ten informational GIF animations. Existing section icons and their overview already have white backgrounds and were kept unchanged. The presentation README documents the filename convention.
- Verification — Rebuilt both asset groups; parsed all eight light SVGs; verified all eight PNGs and ten GIFs; confirmed each light raster asset has a white corner pixel and recorded animation frame counts; visually inspected the light workflow diagram; and ran `git diff --check`. No model training was run.
- Related entries — Decision 158, [`presentation/README.md`](../presentation/README.md), [`build_presentation_assets.py`](../presentation_scripts/build_presentation_assets.py), and [`build_extended_presentation_assets.py`](../presentation_scripts/build_extended_presentation_assets.py)

### R203 — Curated dissertation-publication list created

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, use and cite the author's own publications
- Kind — Curated bibliography and source cleanup
- Outcome — Added `my_publications/README.md` with 19 consecutively numbered bibliographic records and source links. The list covers direct and adjacent works on AI in recruitment and management, employee adaptation and competencies, workforce and automation, management decisions, synthetic data, and organizational digitalization. The pending article on professional stability and competency-loss risk was not listed as published. Removed the root publication-calendar workbook after extracting the records; no article PDFs or workbook were added to the commit.
- Verification — Confirmed numbering 1–19, linked source entries, and exactly one file in `my_publications/`; verified the Excel workbook is absent and ran `git diff --check`.
- Related entries — Decision 159, [`my_publications/README.md`](../my_publications/README.md), and [Decision 154](./DECISIONS.md#154--make-own-work-citation-reminder-unconditional)

### R204 — Forthcoming issue 141 article added as pending

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, use and cite the author's own publications
- Kind — Pending bibliography entry and source cleanup
- Outcome — Added the article “Professional stability and risk of competency loss: conditions for development and professional stagnation” as item 20 in `my_publications/README.md`, marked as expected in issue 141 (January 2027). Its page range and final publication data remain pending. The publisher's schedule gives 31 January 2027 as the publication date for issue 141. Removed the reappearing root Excel workbook after extraction; it is not staged or committed.
- Verification — Confirmed consecutive numbering 1–20, a distinct expected-publication label, exactly one file in `my_publications/`, and no root `.xlsx` file. Checked the publisher issue schedule and ran `git diff --check`.
- Related entries — Decision 160, [R203](./RESULTS.md#r203--curated-dissertation-publication-list-created), [`my_publications/README.md`](../my_publications/README.md), and [publisher schedule for issue 141](https://ljournal.org/journals/trnio/)


### R205 — Dissertation bibliography separated and corrected

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, bibliography preparation
- Kind — Bibliography restructuring and literature research
- Outcome — Renamed `my_publications/` to `dissertation_bibliography/`. Added `my_publications.md` with 20 numbered own-work records and `sources.md` with 31 numbered external references grouped by instructor, Russian and foreign literature, and legal/statistical sources. Corrected the pending own-work entry to issue 140.
- Verification — Confirmed consecutive numbering 1–20 and 1–31, both expected Markdown files, the issue 140 entry, absence of explanatory paragraphs in the bibliography files, and absence of root-level `.xlsx` files.
- Related entries — Decision 161, [`dissertation_bibliography/my_publications.md`](../dissertation_bibliography/my_publications.md), and [`dissertation_bibliography/sources.md`](../dissertation_bibliography/sources.md)


### R206 — Organization, economic and legal source list added

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, organization analysis and legal/economic evidence
- Kind — Company, market, legal and statistical bibliography
- Outcome — Added `dissertation_bibliography/company_sources.md` as the third bibliography file. It contains 23 numbered references for ООО «Термоцентр» (INN 7810834832, OGRN 1117847307511), FNS registries and financial reporting, Saint Petersburg and Russian trade/labor statistics, the Trudvsem API, relevant laws, and current plumbing-related professional standards. Moved the three legal/statistical references from `sources.md` to this file.
- Verification — Confirmed three files in `dissertation_bibliography/`, numbering 1–23 in the new file and 1–28 in `sources.md`, target-company identifiers, and `git diff --check`.
- Related entries — Decision 162, [`company_sources.md`](../dissertation_bibliography/company_sources.md), and [`sources.md`](../dissertation_bibliography/sources.md)

### R207 — GUAP dissertation submission kit

- Date and phase — 2026-12-28, dissertation preparation
- Outcome — Added the [formatting guide](../dissertation_requirements/README.md), six university downloads and three extracts from the regulations.
- Verification — Checked local links, Office archive integrity and the master's title and assignment form. Program-specific GIA requirements remain conditional.
- Related decisions — 163

### R208 — K5 paired model intervals

- Date and step — 2026-12-29, K5 paired model intervals
- Outcome — Regenerated the report with identical metrics.json. All 25 named intervals across five stages match the source metrics in the new regression test.
- Related decision — 164

### R209 — K6 code maintenance

- Date and step — 2026-12-29, K6 code maintenance
- Outcome — Ruff validation and formatting passed across 311 files. All 140 tests passed and each changed notebook retained its cell outputs.
- Related decision — 165

### R210 — K6 current model cards

- Date and step — 2026-12-29, K6 current model cards
- Outcome — Read the active manifest and frozen test metrics for five stages, linked both releases and checked local file references. No weights changed.
- Related decision — 166

### R211 — K6 packaged cold start

- Date and step — 2026-12-29, K6 packaged cold start
- Outcome — A repeat run of the full frozen application checks passed in a fresh isolated profile. Rust formatting, Clippy and verifier lint passed for the timeout change. A new signed build will be verified separately.
- Related decision — 167

### R212 — Management evaluation protocol

- Date and step — 2026-12-29, Management evaluation protocol
- Outcome — Recorded the 24-case protocol, mandatory evidence checks, blinded grading criteria and two-person crossover method in reports/product/paired-review/protocol.md.
- Related decision — 168

### R213 — K6 repository validation

- Date and step — 2026-12-29, K6 repository validation
- Outcome — scripts/check.sh passed including 142 tests, Ruff, frontend build and type checks, contracts, Clippy and the repository secret scan. Vite warns about the main chunk size.
- Related decision — 169

### R214 — K6 macOS release assets

- Date and step — 2026-12-29, K6 macOS release assets
- Outcome — Built and activated prism-20261229-final with database 0010. Verified offline forecasts, exports, OCR, migration, backup, restore, startup and shutdown on an isolated profile. Verified extraction, codesign and identical inventory. Eleven ZIPs plus metadata total 4,190,587,103 bytes. All archive and file checksums passed. Local release files remain ignored and no release was published.
- Related decision — 170

### R215 — Paired management review and timing

- Date and step — 2026-12-29, Paired management review and timing
- Outcome — The model had lower Q error in 17 of 24 cases, with MAE 0.0873 versus 0.1806. All 54 injected mandatory omissions were visible, empty bases were rejected and corrected entries were accepted. The 145-test suite passed. No human timings were imputed. See reports/product/paired-review/results.md.
- Related decision — 171
