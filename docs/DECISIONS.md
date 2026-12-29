The current vacancy source is Trudvsem. [Decision 092](#092--use-the-trudvsem-public-vacancy-api-for-market-snapshots) supersedes the earlier provider choices for F2.

### 001 — Project Python installation

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A1 Verify the local environment, §§ 1.1 and 1.3, select the Python runtime
- Decision — Use uv-managed native CPython 3.12.13 under `.local/python/` because the project requires Python 3.12 on Apple Silicon and the initial lookup found no suitable interpreter.
- Rationale — The interpreter can be installed without adding a global executable. A patch-level pin lets the API and later ML work use the same runtime.
- Alternatives — The installed Homebrew Python 3.11 falls outside the planned version. A system-wide installation would change the environment for other projects.
- Consequences — Reuse the same project paths when running uv. Build the project's virtual environment from the lock file in A2.
- Verification plan — Resolve without downloading, check the real executable path and architecture, import SQLite and TLS support, and verify Git exclusions.
- Related results — [R001](./RESULTS.md#r001--development-tools-and-repository-baseline), [R002](./RESULTS.md#r002--project-python-installation)
- Related decisions — None.

### 002 — Shared paths for project commands

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A1 Verify the local environment, §§ 1.1 and 1.3, establish the tool paths for A2
- Decision — Source [project_env.sh](../scripts/project_env.sh) from Bash entry points and pin the verified [Python](../.python-version) and [Node.js](../.node-version) versions at the repository root.
- Rationale — A single file resolves the root relative to the script. Setup, checks and training can use identical paths even when invoked from subdirectories. The installed native tools can bootstrap the project.
- Alternatives — Repeating exports in each command risks using different caches. Editing a shell profile would affect unrelated projects.
- Consequences — Only processes sourcing this file and their children inherit the paths. npm and Rust versions are recorded in R001 for the A2 workspace manifests. Project caches consume space on the same volume as the datasets.
- Verification plan — Source the file from a subdirectory, verify effective tool paths and versions, compile a native probe, and check exclusions.
- Related results — [R001](./RESULTS.md#r001--development-tools-and-repository-baseline), [R003](./RESULTS.md#r003--local-environment-accepted)
- Related decisions — [001](#001--project-python-installation)

### 003 — Desktop and API workspace layout

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Bootstrap Tauri and FastAPI, §§ 1.1–1.3, establish the workspaces and dependencies
- Decision — Generate the React and TypeScript scaffold with create-tauri-app 4.7.5. Use root npm, Cargo and uv lock files and keep the Rust toolchain under `.local/rustup/`.
- Rationale — The official template supplies the matching Tauri build structure. Root lock files give each language one dependency resolution. A local Rust toolchain and project caches let the bootstrap use the pinned versions without depending on the user's default toolchain.
- Alternatives — Separate package lock files would require separate installation commands and make version drift harder to detect. Using the default stable Rust channel would allow the compiler to change independently of the project.
- Consequences — Install with [setup_dev.sh](../scripts/setup_dev.sh) and verify with [check.sh](../scripts/check.sh). Python and JavaScript dependencies include lint and format tools. The check script scans Git-visible files for secrets. LFS patterns apply to generated data and model artifacts.
- Verification plan — Install from the lock files, validate paths and exact toolchain versions, run lint, type checks, tests and a native desktop launch.
- Related results — [R004](./RESULTS.md#r004--bootstrap-and-locked-installation)
- Related decisions — [001](#001--project-python-installation), [002](#002--shared-paths-for-project-commands)

### 004 — Development service lifecycle

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Bootstrap Tauri and FastAPI, §§ 1.1, 1.3 and 8.1, start and stop the bootstrap services
- Decision — Let the Python development launcher own the API, Vite and Tauri processes. Pass a bound loopback listener to Uvicorn and wait for HTTP readiness before opening the desktop window.
- Rationale — Passing the already-bound listener avoids a race when assigning an ephemeral port. Starting Tauri after both readiness checks ensures that the frontend is reachable and the service has started. Independent process groups let the launcher clean up commands that have spawned their own children.
- Alternatives — A fixed API port could conflict with another application. A shell command that only starts children in the background would require separate readiness and cleanup logic.
- Consequences — The development profile is selected by name under `.local/profiles/`. Vite uses loopback port 1420. The bootstrap window has no privileged commands. The profile and API contract will be extended in the steps that introduce persistence and client access.
- Verification plan — Run the health endpoint checks and open the desktop through the launcher. Close the only window and confirm both HTTP listeners stop.
- Related results — [R005](./RESULTS.md#r005--first-native-build-and-recovery), [R006](./RESULTS.md#r006--desktop-and-api-bootstrap-accepted)
- Related decisions — [003](#003--desktop-and-api-workspace-layout)

### 005 — Recruitment stage transitions and concurrency

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A3 Define the recruitment workflow and feature availability, § 2.1, specify responsibilities, transitions and corrections
- Decision — Enter a stage when work starts, record its completion separately, and require a revision check and an audit event for each stage change. Keep candidate and application archive states separate.
- Rationale — Entry and completion answer different questions for the funnel and model. A revision check prevents an outdated write from replacing a confirmed transition. Separate archive states preserve the status and history of competing applications.
- Alternatives — A single timestamp for entry and completion would make time in stage and feature availability ambiguous. Rewriting an old event would break the evidence behind past predictions.
- Consequences — SQLite and the API need revision checks, immutable stage history and explicit correction commands. Skip eligibility follows the version attached to the application.
- Verification plan — Review the transition cases now. Exercise the persistence constraints on A4 and represent conflicts and explicit commands on A5.
- Related results — [R007](./RESULTS.md#r007--recruitment-workflow-reviewed)
- Related decisions — None.

### 006 — Availability cutoffs and versioned facts

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A3 Define the recruitment workflow and feature availability, §§ 2.1, 7.1 and 7.2, define temporal boundaries
- Decision — Record event time and confirmation time separately. Resolve snapshots with the stage cutoff, the ordering of confirmed operations and the exact versions of the facts and vacancy requirements.
- Rationale — Late entry and corrections are normal in the recruitment workflow. A date on an assessment cannot establish that a historical prediction had access to it. Version links preserve the evidence used by the prediction.
- Alternatives — Resolving from the latest confirmed values or sorting only by event dates would make a past snapshot change when new information is entered.
- Consequences — Data storage and API contracts need provenance and time metadata. The feature builder excludes later confirmations and skips prediction checkpoints for inapplicable stages.
- Verification plan — Review the late-entry and requirements revision examples now. Verify unchanged historical inputs on D1.
- Related results — [R007](./RESULTS.md#r007--recruitment-workflow-reviewed)
- Related decisions — [005](#005--recruitment-stage-transitions-and-concurrency)

### 007 — Versioned SQLite schema and referential integrity

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A4 Add the recruitment schema and initial migration, §§ 2.2 and 8.1, define the storage model and migration
- Decision — Keep named constraints in SQLAlchemy metadata, store the reviewed DDL in Alembic revision 0001 and enable foreign keys on each SQLite connection. Use composite keys to keep applications, requirement versions and dependent rows in the correct vacancy.
- Rationale — A fixed migration can reproduce the initial database after the application model evolves. SQLite can enforce ownership, duplicate prevention and valid ranges even when data comes from different service operations. Triggers make requirement versions and stage events append-only while permitting profile retention operations.
- Alternatives — Creating tables from the latest metadata at every launch would discard schema history. Relying on service checks for all uniqueness and ownership rules would permit inconsistent records through other writers.
- Consequences — Future schema changes need explicit revisions. Stage transition eligibility, optimistic concurrency commands and file operations will be enforced by the service layer. Database migration currently targets an explicit profile path.
- Verification plan — Migrate a fresh file, compare metadata with the migrated schema, exercise constraints and candidate deletion, and test the downgrade and re-upgrade on disposable synthetic storage.
- Related results — [R008](./RESULTS.md#r008--initial-schema-review-and-test-run), [R009](./RESULTS.md#r009--initial-sqlite-migration-accepted)
- Related decisions — [005](#005--recruitment-stage-transitions-and-concurrency), [006](#006--availability-cutoffs-and-versioned-facts)

### 008 — Vacancy cost grain and time representation

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A4 Add the recruitment schema and initial migration, §§ 2.2, 6.5 and 11, choose monetary and temporal storage
- Decision — Store one expense per vacancy and source line, represent amounts in integer minor units with exchange rate provenance, and store event instants as UTC microseconds.
- Rationale — Vacancy-level expenses avoid duplicating cost when a vacancy has multiple applications. Integer amounts retain the exact currency precision. UTC instants give unambiguous ordering independently of the profile timezone.
- Alternatives — Storing costs per applicant would confuse the cost denominator. Binary floating-point amounts would lose precision. Local timestamp strings would make repeated clock times ambiguous.
- Consequences — Analytics must aggregate expenses before joining vacancy-level hiring statistics. The API converts timestamps and calendar dates at its boundary.
- Verification plan — Record multiple applications for one vacancy, submit the same expense source line twice and verify the unique row and total.
- Related results — [R009](./RESULTS.md#r009--initial-sqlite-migration-accepted)
- Related decisions — [007](#007--versioned-sqlite-schema-and-referential-integrity)

### 009 — Contract-first API and reproducible client types

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A5 Publish API contracts and TypeScript types, § 2.3, define routes, inputs, errors and generated types
- Decision — Maintain an OpenAPI 3.1 source in `packages/contracts`, validate synthetic examples against it, and generate client types with a locked openapi-typescript version. Define business operations before implementing their handlers at the corresponding stages.
- Rationale — One documented contract gives the desktop, services and acceptance tests the same fields and operation semantics. Schema validation catches examples that no longer match. The generated file can be checked without changing the worktree.
- Alternatives — Individually maintained client types could drift. Generating the full contract solely from the current FastAPI routes would omit the future operations or require placeholder business handlers.
- Consequences — Use versioned domain routes, cursor pagination, replayable mutation keys, structured errors and typed jobs. Upload limits define the bytes and file count accepted before E3 processing. Future route implementations must preserve the contract or update its version, types and checks together.
- Verification plan — Validate examples, check operation IDs and security declarations, regenerate types and build the consuming desktop.
- Related results — [R010](./RESULTS.md#r010--openapi-and-example-validation), [R011](./RESULTS.md#r011--local-api-contract-and-readiness-accepted)
- Related decisions — [005](#005--recruitment-stage-transitions-and-concurrency), [007](#007--versioned-sqlite-schema-and-referential-integrity)

### 010 — Local readiness separate from model verification

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A5 Publish API contracts and TypeScript types, §§ 2.3 and 8.1, verify shell, API, database and model metadata compatibility
- Decision — Keep a process-only health endpoint and a read-only readiness endpoint tied to SQLite revision 0001. Use an allowlisted Tauri command that calls only the local readiness endpoint on the port assigned at launch.
- Rationale — A responsive process can still have an incompatible database. A dedicated readiness request distinguishes the two. A scoped native command keeps the webview independent of the API port and avoids adding a general-purpose network bridge. Metadata compatibility alone cannot establish that a model bundle is verified.
- Alternatives — A process-only health check would admit an incompatible profile. Letting the renderer select arbitrary URLs would broaden native access. Treating an absent model as a database failure would prevent local profile startup.
- Consequences — An empty migrated database can open the desktop with a separate model status. The launcher creates a database for a fresh development profile. Existing incompatible profiles report failure and remain available for migration and recovery work. The feature version is revisited when the D1 feature rules are frozen.
- Verification plan — Check missing, invalid, incompatible and migrated SQLite files, compare model schema metadata, and launch the real native window on a new profile.
- Related results — [R011](./RESULTS.md#r011--local-api-contract-and-readiness-accepted)
- Related decisions — [007](#007--versioned-sqlite-schema-and-referential-integrity), [009](#009--contract-first-api-and-reproducible-client-types)

### 011 — Graphite and bronze desktop identity

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Desktop shell follow-up requested by the owner, §§ 1.1, 9.5 and 13, replace the starter icon
- Decision — Use a three-facet bronze prism on graphite as the PRISM-AI mark for the bootstrap window and macOS application icon.
- Rationale — The warm restrained palette suits the requested visual direction. The geometric silhouette stays legible in small icon variants, and the same source keeps the desktop and bundle assets consistent.
- Alternatives — A recolored template icon would still carry the starter design. A text wordmark would occupy too much space in small Dock and Finder icons.
- Consequences — Preserve the [RGBA master](../apps/desktop/assets/prism-ai-icon.png) and generate icon sizes for macOS separately from the lightweight display PNG. The general application UI remains scheduled for E.
- Verification plan — Decode the ICNS sizes, build the application and inspect the logo in the native window.
- Related results — [R012](./RESULTS.md#r012--desktop-branding-verified)
- Related decisions — [003](#003--desktop-and-api-workspace-layout)

Image source generated with the built-in ImageGen tool. Prompt below.

> Use case: logo-brand. Generate one finished 1024×1024 macOS application icon for the original PRISM-AI recruiting application. Straight-on orthographic view, perfectly centered, with a near-black graphite rounded-square tile occupying about 84% of the canvas, symmetrical margins, and true alpha outside the tile. On the tile, create one unmistakable large three-facet triangular optical prism mark, made from three bold planar shapes separated by two wide graphite seams. Use muted warm bronze, pale copper and a tiny warm champagne edge highlight. Clear silhouette and large visual mass, legible in the Dock at 32 pixels. Understated premium macOS visual language, satin materials, subtle tonal depth, precise clean edges, calm contrast. Within the tile behind the emblem, use a smooth charcoal gradient, with no pattern. No blue, no yellow, no lettering, no words, no AI sparkle, no icons around it, no watermark, no mockup, no perspective on the tile, no cast shadows outside it. Deliver only the app icon, with cropped square composition and genuinely transparent corners.

### 012 — Rebuild the executable when its icons change

- Date and phase — 2026-12-12, phase A
- Step and plan reference — A2 Desktop shell follow-up, §§ 1.1 and 13, correct the native Dock icon after an incremental build
- Decision — Declare both native icon assets as inputs to the Rust build script.
- Rationale — Before rebuilding, byte inspection showed the old ICNS still present in the debug executable and the new ICNS absent. Tauri reads the icon during code generation. The frontend asset can refresh independently of the native binary.
- Alternatives — A one-off clean build would refresh existing output but would leave the incremental build defect. Setting a second native icon at runtime would duplicate Tauri's development icon path.
- Consequences — Cargo rebuilds the application when the PNG or ICNS changes. The packaged app still gets its configured ICNS through Tauri's bundle configuration.
- Verification plan — Inspect the rebuilt executable for both icon byte sequences, inspect Cargo's recorded inputs, and check the actual PRISM-AI Dock tile.
- Related results — [R013](./RESULTS.md#r013--new-icon-confirmed-in-the-macos-dock)
- Related decisions — [011](#011--graphite-and-bronze-desktop-identity)

### 013 — Distinguish publisher metadata from acquired source evidence

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B1 Register sources, § 3.1, record the eight planned sources and supporting references
- Decision — Use stable source IDs, preserve version and metadata evidence, and distinguish access to a description from acquisition and validation of the data itself.
- Rationale — The author page, file version and label provenance answer different questions. Matching the observed source fields and units on B2 is necessary before a profile can supply generator parameters. The registry separates educational labels, published aggregates, official vocabularies and observed source data.
- Alternatives — A flat list of URLs would not establish version or access. Assuming a dataset card proves the sample is representative would overstate what the source supports.
- Consequences — Acquisition and profiling use the same IDs. Unknown label generation remains explicit. Raw responses and archives stay outside Git, with evidence and provenance in tracked metadata.
- Verification plan — Check coverage of the eight numbered sources and references, duplicate source IDs, and official Kaggle metadata and versions.
- Related results — [R014](./RESULTS.md#r014--official-dataset-metadata-reviewed), [R016](./RESULTS.md#r016--source-registry-and-notebook-environment-accepted)
- Related decisions — None.

### 014 — Keep notebook tools in the project virtual environment

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B1 Verify Jupyter, §§ 1.1 and 1.3, select compatible tools and local paths
- Decision — Install JupyterLab, ipykernel and nbconvert in a locked analysis dependency group and register the prism-ai kernel under the virtual environment prefix. Keep config, data, notebook runtime and caches under the repository. Bound nbconvert to 7.16.x for the verified Apple Silicon environment.
- Rationale — The broad resolution failed when a transitive package did not provide a suitable macOS arm64 distribution. The compatible resolution installs using the project's exact Python. Dedicated project paths keep notebook state separate from other work.
- Alternatives — Installing into a user-wide Jupyter environment would allow the kernel and packages to drift. Retaining the incompatible resolver result would leave the export workflow unusable.
- Consequences — Use setup_analysis.sh to install the analysis tools and notebooks.sh to launch JupyterLab. The ordinary development sync retains separately installed analysis tools. Later upgrades must repeat kernel execution and export checks.
- Verification plan — Confirm the kernelspec and the executable from a real notebook cell. Retain the executed notebook and export to HTML.
- Related results — [R015](./RESULTS.md#r015--local-jupyter-installation-and-kernel-probes), [R016](./RESULTS.md#r016--source-registry-and-notebook-environment-accepted)
- Related decisions — [001](#001--project-python-installation), [002](#002--shared-paths-for-project-commands)

### 015 — Preserve source files and derive a row-free inventory

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B2 Register source versions and checksums, §§ 1.3 and 3.2, capture immutable downloads and verify table structure
- Decision — Record exact download inputs, verify SHA-256, and extract CSV members into versioned raw directories without replacing an existing file with different content. Publish a structural inventory with counts and field names.
- Rationale — Raw archives remain available for reproducibility while the public development history contains provenance and metadata. CSV parsing counts logical records including quoted multiline text. XLSX inspection reads cell values and avoids workbook links or formulas as executable input.
- Alternatives — Extracting directly over existing files would erase evidence of revisions. Committing the inputs would expose source records and conflict with local data handling.
- Consequences — The inventory explicitly records acquired versions and preserves each published split. B3 reads the validated artifacts rather than drawing parameters from publisher descriptions.
- Verification plan — Regenerate and compare the inventory, compare publisher sizes and announced fields where available, and test unsafe archive names and preservation of modified raw files.
- Related results — [R017](./RESULTS.md#r017--registered-files-acquired), [R019](./RESULTS.md#r019--source-inventory-accepted)
- Related decisions — [013](#013--distinguish-publisher-metadata-from-acquired-source-evidence)

### 016 — Apply documented fallbacks for restricted and incomplete references

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B2 Register source versions and checksums, §§ 3.1–3.3, scope substitutes for unavailable sources and fields
- Decision — Keep XING outside the primary generator, use the planned manual public-card fallback for hh.ru on B5, and pin an official English ESCO v1.2.1 API subset. Use the actual HRMD columns when designing later profiles.
- Rationale — The XING and hh.ru probes failed. The ESCO portal requires an email and privacy acceptance for its full CSV, while official versioned API queries returned usable records. The acquired HRMD sheet has no ready-made shortlist or 90-day retention field.
- Alternatives — Charging an absent field to the workbook would invalidate provenance. Historical API responses or a broader unverified mirror would weaken the evidence for the chosen sample.
- Consequences — ESCO provides candidate terminology, not a market distribution. For HRMD, use the actual dates and only construct retention if the observation rules can be established. Do not execute a serialized third-party FairCV object array. Use the controlled synthetic audit set and eligible diagnostics.
- Verification plan — Keep the delay and substitution reasons in the acquisition metadata and revisit any uncovered role or parameter when compiling B5 and B6 evidence.
- Related results — [R018](./RESULTS.md#r018--availability-and-schema-discrepancies), [R019](./RESULTS.md#r019--source-inventory-accepted)
- Related decisions — [013](#013--distinguish-publisher-metadata-from-acquired-source-evidence)

### 017 — Freeze row grouping before profiling

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B3 Define reproducible source splits, §§ 3.2 and 7.1, define stable groups and distinct development folds
- Decision — Assign connected identity and duplicate groups together using seed 20261030. Target 70/7.5/7.5/15 for train, model selection, calibration and test. Keep row memberships local and track checksums and counts.
- Rationale — Row-level assignment can place the same resume, applicant identifier or vacancy template on both sides. The available source fields support a conservative connected-component grouping. Fixed development folds keep calibration independent from model selection.
- Alternatives — Random ungrouped splitting would leak repeated records. Grouping every title as a vacancy would conflate unrelated openings in the HR tables. Applicant and employee data use different namespaces where common numeric IDs lack evidence of linkage.
- Consequences — Training, survey and employee partitions agree for verified shared Employee ID keys. The synthetic applicant table stays independent. Ranking is evaluated against held-out vacancy templates. Dated tables carry a separate diagnostic split outside of final test.
- Verification plan — Check every active group for overlap, compare output to a second run, and inspect published and temporal boundaries.
- Related results — [R020](./RESULTS.md#r020--source-identity-and-date-probes), [R022](./RESULTS.md#r022--source-split-release-accepted)
- Related decisions — [013](#013--distinguish-publisher-metadata-from-acquired-source-evidence), [015](#015--preserve-source-files-and-derive-a-row-free-inventory)

### 018 — Preserve the SkillSpan test and rebuild eligible validation

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B3 Define reproducible source splits, § 7.1, handle publisher-fold overlap
- Decision — Preserve the complete published SkillSpan test and exclude earlier records connected to it through exact normalized text or repeated indices. Repartition the retained development groups because none of the original validation groups remain eligible.
- Rationale — The source indices repeat across files and identify multiple sentences, with no verified unique sentence or posting interpretation in the selected release. Dropping the grouping constraint would overstate disjointness. The complete published test remains unchanged.
- Alternatives — Using the distributed folds directly permits exact sentence overlap. Grouping only by exact text keeps more development rows but leaves repeated index groups across partitions without evidence they are independent.
- Consequences — The development subset is smaller and supports only bounded diagnostics. Its results must cite the pinned export and the resulting split instead of being presented as a reproduction of the article's exact evaluation.
- Verification plan — Compare published test row counts and membership, assert no active group overlap, and preserve the rejected first-run evidence locally.
- Related results — [R021](./RESULTS.md#r021--published-skillspan-overlap), [R022](./RESULTS.md#r022--source-split-release-accepted)
- Related decisions — [017](#017--freeze-row-grouping-before-profiling)

### 019 — Read each profiling fold through its frozen membership

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, §§ 5.1 and 7.1, prepare source loading and analysis dependencies
- Decision — Read source records through a verified, explicitly selected fold and default to train for profiling. Install the report and diagnostic model libraries in the locked analysis group.
- Rationale — The source checksum, membership checksum and expected row order connect analysis to the accepted split. Selecting a separate fold explicitly prevents the profiling interface from accidentally returning holdout data. The Apple Silicon package run confirmed native model fitting and report export.
- Alternatives — Reading a full dataset and relying on each notebook to apply a filter would create inconsistent boundaries. A shared system Python would leave tool versions outside the project lock.
- Consequences — Profiles, diagnostics and notebooks can share the validated reader. Model selection, calibration and temporal validation are requested separately.
- Verification plan — Compare selected training counts against the source manifest, detect membership tampering, and prove that the installed package set can fit a synthetic diagnostic and write report formats.
- Related results — [R023](./RESULTS.md#r023--profiling-inputs-and-local-analysis-tools-verified)
- Related decisions — [014](#014--keep-notebook-tools-in-the-project-virtual-environment), [017](#017--freeze-row-grouping-before-profiling)

### 020 — Publish aggregates under an explicit field policy

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, § 5.1, define table-specific statistics and publication scope
- Decision — Retain source semantics in a versioned field policy. Export numeric summaries, missingness, grouped category frequencies and time aggregates from the frozen train fold. Require a support of ten for named categories and conditional groups. Use Wilson intervals for proportions and binomial order statistics for medians when the sample supports them.
- Rationale — The same heading can represent a different value or stage across sources. The policy records known units, forecast availability, permitted fields and mappings. The exported summaries preserve observed ranges, IQR counts and missing endpoints without including row-level records or text.
- Alternatives — A universal column mapping would conflate source labels. Unrestricted categorical display would expose rare source values. Removing extremes before profiling would alter the evidence for generator tails.
- Consequences — ESCO and Ashby have reference reports with provenance and scope. The other acquired sources have train profiles. B6 decides which aggregate can support each synthetic parameter after verifying population, definition and applicability.
- Verification plan — Test publication and date rules, count train inputs against B3, and verify every report and evidence interval.

### 021 — Compare source diagnostics on independent folds

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, §§ 5.1 and 7.1, evaluate usable source targets
- Decision — Compare Logistic Regression or Ridge against CatBoost using explicit per-table diagnostic inputs. Fit on train, choose CatBoost iteration count on the selection fold and calibrate classification probabilities on the calibration fold before evaluating the group-held-out test. Fit separate earlier-to-later diagnostics where dates support the split. Use character-shape features for SkillSpan and keep memberships at sentence-group level.
- Rationale — The target represents only its source definition. Source rules exclude identifiers, protected fields and direct answer proxies. Keeping model selection and calibration separate supports interpretation of held-out scores. Shape features provide a narrowly scoped diagnostic of skill tagging without exposing source tokens.
- Alternatives — A single score pooled across sources would combine unrelated targets. A model using decision rationale could learn the recorded answer. Original word features could identify source phrases and would change the scope of the SkillSpan result.
- Consequences — The reports describe predictability within the observed datasets. Benchmark numbers cannot verify the generator, business impact or equal treatment in deployment.
- Verification plan — Compare all diagnostic result manifests, check temporal runs outside final test and confirm target definitions and declared inputs.

### 022 — Make interactive reports self-contained with readable plot data

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B4 Record dataset profiles and analysis reports, § 5.1, generate reviewable outputs and execute local notebooks
- Decision — Inline Plotly in charted reports, emit histogram values as ordinary numeric arrays and keep adjacent JSON data for review. Generate notebook cells with repository formatting and execute each notebook using the local kernel. Keep trial runs in the repository's ignored local archive.
- Rationale — Self-contained reports open offline and numeric arrays can be inspected without decoding. The first export produced packed arrays that triggered the existing secret scan. Readable chart values allow that scan to keep its normal scope. Checked notebook templates keep reruns consistent with the repository checks.
- Alternatives — Loading Plotly from a CDN would require network access. Excluding generated HTML from scanning would remove coverage for the report contents.
- Consequences — Each charted source report includes its own Plotly runtime. The report index links to separate chart and notebook artifacts.
- Verification plan — Open a generated chart, check the companion data, scan the complete release and inspect each notebook's execution counts.

### 023 — Use a fixed set of public market analogues for the engineering corpus

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, § 3.3, collect job cards and define role requirements
- Decision — Record dated observations from public cards, including archived posts and separately flagged indexed snapshots. Preserve source wording distinctions as structured observations, then define separate market-based scenarios for engineering equipment selection, technical sales, procurement, design, installation and service.
- Rationale — The hh.ru API probe returned HTTP 403. Public cards and open indexed snapshots still provide concrete role tasks, experience wording and available compensation context. The company register confirms the target business activity. The public material reviewed so far does not establish the target company's own job requirements or hiring outcomes.
- Alternatives — Using API results alone blocked the fixed sample. Copying posting titles and experience badges alone would discard differences between full descriptions and summary badges. Treating a platform pay estimate as an observed employer amount would introduce a false data point.
- Consequences — Card pay remains in its reported units and form. The role matrix defines synthetic gross monthly pay and experience intervals as assumptions. Unknown admissions remain explicit until verified per vacancy. The public market observations can inform vocabulary and scenarios.
- Verification plan — Check dates, sources, coverage of the priority families, compensation semantics and the mapping from each skill requirement to its supporting observations.

### 024 — Freeze engineering scenario partitions before rendering resumes

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, § 3.3, prepare held-out import and matching examples
- Decision — Preassign each of 36 role profiles to development or holdout with both partitions represented within each family and level. Lock this assignment in the role matrix before writing resume wording and layouts. Use separate wording and layout groups for the two partitions.
- Rationale — Role and template reuse can reward matching memorized phrases. Stratification preserves a meaningful check of each family and level. Evidence classes distinguish an exact skill statement, a contextual equivalent, explicit negation, an unconfirmed claim and a similar term about another task.
- Alternatives — A random file split could put the same profile and variant wording on both sides. Holding out an entire role family would remove it from development and change the purpose of the first acceptance corpus.
- Consequences — Later import and matching tuning uses the development portion. Keep the role assignments and held-out expectation files versioned for the final benchmark. Treat the annotated examples as a controlled evaluation of evidence interpretation.
- Verification plan — Validate both partitions for every family and level, then check phrase and layout disjointness when the resume fixtures are rendered.

### 025 — Render versioned resume fixtures from reviewed evidence phrases

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B5 Build the engineering skills corpus, §§ 3.3 and 5.1, publish the annotated documents and verification artifacts
- Decision — Author two distinct phrases for every required skill, evidence class and partition. Render the cases as TXT, DOCX, text PDF and image-only PDF with synthetic identifiers. Derive expected fields from the scenario inputs and record the exact supporting excerpt alongside its label. Keep holdout wording and layouts outside tuning.
- Rationale — Structured expectations make it possible to check omitted fields and detect agreement based on the wrong skill. Genuine image-only files exercise the later OCR path. Deterministic PDF and DOCX generation allows a local repeat to verify every published document hash.
- Alternatives — A plaintext-only corpus would leave document import unexercised. OCR PDFs with a preexisting text layer could be read without running OCR. Uniform positive descriptions would miss contextual ambiguity and negation.
- Consequences — The benchmark describes a single required skill per case. Profile or document count cannot establish performance on observed hiring. Production Tesseract handling is verified on E3, with the holdout reserved for evaluation after rules are fixed.
- Verification plan — Verify each file and its evidence, reproduce the release bytes, run independent local OCR for readability, and execute the aggregate report notebook.

### 026 — Register generator settings with bounded source transfers

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B6 Document evidence for generator parameters, §§ 5.1, 5.3 and 7.1, approve source use and record assumptions
- Decision — Keep the B4 observation release immutable and publish a separate parameter register. Use the screening source for whole-month experience shape within scenario seniority bands. Use HRMD for relative hire-to-join delay shape and give the synthetic accepted-offer-to-start distribution its own median. Keep individual hiring targets, workbook cost and the publisher's first-hire timing in their source scopes.
- Rationale — Experience duration has a usable unit even though the source population differs. The source timing values preserve useful delay variation. Every HRMD train record contains at least one accepted offer and dates of hiring and joining. The currency, offer timeline and unit of observation remain unresolved. Ashby reports a different endpoint. Unsupported payroll, funnel and employment outcome quantities require explicit design assumptions.
- Alternatives — Pooling sources by similar headings would lose the original denominators and endpoints. Copying observed category shares would replace the engineering role scenario with the makeup of the source cohort.
- Consequences — Phase C configurations can select only declared parameter keys. Any new assumption or transfer needs an evidence entry and a new compatible register release. The associated source catalog retains diagnostics and optional sources with their restricted uses.
- Verification plan — Regenerate the source measurements from frozen inputs, compare the release to a second run and verify every parameter's basis and source disposition.

### 027 — Check source binary scores under separate calibration and assessment

- Date and phase — 2026-12-12, phase B
- Step and plan reference — B6 Document evidence for generator parameters, §§ 5.3 and 7.1, review source binary transition candidates
- Decision — Fit a diagnostic logistic baseline using source train rows, calibrate on the calibration fold and examine the outcome on the model-selection fold. Use isotonic with at least 1,000 calibration observations in each class and Platt for an eligible smaller two-class fold. Use the smoothed train rate if the calibration sample has one class.
- Rationale — The wide variation in source accuracy helps identify differences in source label construction. Calibration on disjoint groups preserves the meaning of the check and leaves the frozen test group independent of this decision. The recorded outcomes lack a demonstrated equivalence to the project funnel.
- Alternatives — An in-sample calibrator would overstate predictive agreement. Carrying source selection probabilities directly into the simulation would import an unknown label rule and prevalence.
- Consequences — These metrics remain diagnostic. The published receipts record eligible future calibration paths without adopting the fitted coefficients as production or generator settings.
- Verification plan — Record the actual calibration counts and metrics for each probe. Unit-check the isotonic, Platt and one-class fallback branches.

### 028 — Use a typed relational Parquet release

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C1 Define canonical schemas and label configuration, §§ 5.2 and 5.3, freeze grains, types and split boundaries
- Decision — Define candidate and vacancy entities, one unique application per pair, and separate versioned records for requirements, documents, matches, events, offers and expenses. Store potential labels, observed employment outcomes and fairness fixtures with separate visibility rules. Lock PyArrow and use the compliant Parquet list element name to preserve the typed schema across a Snappy round trip.
- Rationale — Recruiting events and decisions occur at different grains and need independent occurrence and availability times. UTC microseconds align with local storage. The financial quantities retain exact minor units. A dedicated label boundary prevents latent fit, future outcomes and synthetic scenarios from leaking into the feature sources.
- Alternatives — A wide table would duplicate candidates and vacancy costs and flatten event history. Plain CSV would lose nullability, timezone and Arrow field role metadata.
- Consequences — The analytical validator checks types, nullable fields, unique keys, same-partition references, contextual document ownership, cutoff availability and measured-outcome eligibility. Phase C3 will fill these tables and Phase C4 will verify whole-release chronology and replay.
- Verification plan — Write and read every declared table with Snappy. Verify duplicate and cross-partition constraints, later document rejection and distinct missing and zero values.

### 029 — Fix model target windows and business measure endpoints

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C1 Define canonical schemas and label configuration, §§ 6.1–6.5, approve label and metric rules before experimentation
- Decision — Adopt the planned quality and match weights and version role KPI ranges, observation windows, analytical endpoints and aggregation rules. Use two configuration files whose covered settings are checked against the B6 register. Treat the six role KPI ranges as synthetic scenario settings.
- Rationale — Role-specific bounds preserve the intended direction of each KPI. The installation rework measure illustrates why some targets require inversion. Effective acceptance gives a fill date while a confirmed start gives a hire count. Keeping these endpoints distinct allows comparable vacancy costs and duration reporting.
- Alternatives — Learning bounds after viewing predictions would weaken the fixed target definition. Treating an offer or a status flag as an employment start would inflate hires and hide revocations.
- Consequences — C2 implements the configured calculations, including an unknown result when observation or coverage is insufficient. The alternative quality weight sets remain available for the phase D sensitivity experiment.
- Verification plan — Check that all role families have valid bounds and windows, that weights agree with reviewed settings and that the contract agrees with the schema's target fields.

### 030 — Implement shared evidence and quality calculations

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C2 Implement recruitment labels and metrics, §§ 6.1 and 6.2, implement versioned score and target rules
- Decision — Implement the match components and potential and observed quality functions in `ml/evaluation`. Keep mandatory evidence and its references alongside the scores. Interpret verified employment periods as half-open calendar intervals and count full calendar months after merging overlap. Require confirmed events and an approved KPI window for observed outcomes.
- Rationale — Inapplicability and insufficient evidence have different effects on weighted matching. A mandatory requirement's verification state remains visible regardless of its numerical weight. Delayed confirmation and incomplete observation change which components are available at a report cutoff.
- Alternatives — Filling unknown scores with zero would turn missing evidence into a mismatch. Using unadjusted days or counting job intervals independently could overcount relevant experience. Reweighting three observed quality components would change the meaning of Q.
- Consequences — The generator and future API can share the same scoring rules. PyYAML is a runtime dependency for the versioned business configuration. Formula inputs still require confirmed evidence and role limits.
- Verification plan — Check missing, partially confirmed and zero-weight evidence, overlap, KPI windows, cutoff visibility and day-365 exit cases.

### 031 — Compute report cohorts and model comparisons from explicit inputs

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C2 Implement recruitment labels and metrics, §§ 6.3–6.5, implement durations, costs, references and predictive metrics
- Decision — Resolve effective accepted offers and starts as of the report instant. Count expenses once per covered vacancy and use the confirmed starts for those same vacancies as the cost denominator. Keep comparative effectiveness inputs and the tier and size of the historical baseline. Use paired application IDs for stage deltas, configurable bootstrap clusters and training-only censoring probabilities for survival Brier.
- Rationale — An accepted offer can lose its fill status after a confirmed revocation before the start. Cohort filtering and a common covered denominator preserve the meaning of cost per hire. Explicit model coverage preserves the distinction between a quality metric and the availability of a prediction. Reusing the same rows or clusters respects pairing in a stage change.
- Alternatives — Summing applicant-level costs would repeat vacancy expenses. Using a different cohort per stage would mix model improvement with changes in coverage. Refitting censoring probabilities on the test cohort would change the evaluation protocol.
- Consequences — Currency conversion consumes a supplied dated rate together with its source. Survival metrics report their support and suppress unsupported horizons. Plans for actual model comparison and weight-sensitivity runs remain on phase D.
- Verification plan — Check closed vacancy costs with zero hires, offer revocation, historical backoff, scenario ROI, tied risks, NDCG grouping, analytical Brier and paired uncertainty. [IPCW definition](https://scikit-survival.readthedocs.io/en/stable/api/generated/sksurv.metrics.brier_score.html)

### 032 — Freeze synthetic assignments before generating events

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C3 Link profiles and generate the synthetic timeline, §§ 5.2 and 5.3, allocate entities and application quotas
- Decision — Build a versioned population plan from the complete B6 parameter register. Shuffle opaque candidate and vacancy identities into sealed groups with the approved seed, then assign application pairs within each group. Allocate exact family and cross-family quotas. Use development role profiles and the training experience histogram. Reserve a separate fairness namespace and a separate acceptance profile.
- Rationale — Allocating the entities first prevents person and vacancy overlap for valid assignment rows. An initial same-family assignment for each person and every vacancy provides real entity coverage. Repeating across distinct vacancies models a candidate's search without duplicating a person or application. Drawing jointly from eligible candidates and vacancies preserves allocations when a small vacancy pool saturates.
- Alternatives — Splitting rows after generation would allow related applications across groups. Unconstrained pairing could leave unused entities and duplicate pairs. Moving holdout phrases into generation would weaken the separate matching benchmark.
- Consequences — The release has a reproducible membership fingerprint and independent coverage checks before timeline facts or labels are generated. The acceptance profile has its own scale and identities. The next generator steps consume the approved assignments.
- Verification plan — Reproduce the full release and acceptance manifests, check role and split quotas, reject a cross-partition link and verify supported experience sampling and fallback.

### 033 — Generate recruitment evidence in operational order

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C3 Link profiles and generate the synthetic timeline, §§ 5.2–5.3 and 6.1–6.3, generate texts, process events and outcomes
- Decision — Generate profile and document evidence first, follow confirmed recruiting transitions, and reserve vacancy capacity from offer confirmation until confirmed decline, revocation or start. Keep the seat filled after a start. Generate potential outcomes for each application and observed outcomes from confirmed employment evidence as of the common cutoff. Store controlled age pairs in a dedicated audit table.
- Rationale — Stage ordering gives each score a traceable source and evidence date. Unresolved offers need capacity to prevent concurrent overbooking. The role corpus supplies engineering terminology and requirements. The training experience histogram supplies a shared seniority-band shape, and the manifest records sample support and backoff for each target role and level. The HRMD hire-to-join profile supplies the shape of the synthetic start delay. B6 found that reviewed source outcomes use different definitions, so recruitment and employment probabilities use the reviewed scenario settings.
- Alternatives — Sampling independent stage columns would create impossible sequences. Sampling experience directly from real candidate records would reuse individuals. Reusing source hiring classifiers would import different target definitions into the release.
- Consequences — The synthetic candidate can apply to more than one vacancy. The process models vacancy capacity and candidate-vacancy outcomes. Exclusive employment across separate vacancies remains outside this scenario. Manifests preserve the schema, input hashes, date, approved parameters and evidence support. Training data and audit variants have separate namespaces.
- Verification plan — Check that events follow their predecessors and availability dates, offer activity stays within vacancy capacity, denied or unresolved applications expose no observed post-hire targets, and each controlled pair changes only its audit attribute.
- Evidence — [Generator](../ml/data_generation/build_dataset.py) and [B6 review](../reports/source-evidence/b6-v1/summary.md).

### 034 — Validate exact replay and physical Parquet membership

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C4 Reproduce the acceptance dataset, §§ 5.2–5.4, verify files, membership, timing and labels
- Decision — Run the canonical generator twice on the dedicated acceptance population. Read both outputs back and validate their file digests, key constraints, slot occupancy, time cutoffs and exact frozen IDs. Compare every file including the manifests and retain both local runs and a versioned evidence receipt.
- Rationale — Reopening Parquet checks whether storage preserves the data-level contract. Frozen membership catches altered application relationships or reassigned roles even if all total counts are preserved. Exact file comparisons provide a stronger check than comparing summaries.
- Alternatives — Relying on one generation pass could miss nondeterministic serialization. Checking only schema and totals would fail to detect swapped role or application relationships.
- Consequences — Repeatable acceptance checks precede the full release. A release path rejects existing output, and partial directories remain available for diagnosis.
- Verification plan — Compare independent generated outputs and mutate generated fixtures to test frozen membership, future-confirmed transitions and audit pair controls.
- Evidence — [Acceptance protocol and replay](../reports/synthetic/v1/acceptance/validation.md).

### 035 — Freeze a common source table and fit protocol for generator comparison

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C5 Compare generators, § 5.4, choose comparable inputs, development splits and benchmark methods
- Decision — Compare five methods on the same deterministic 12,000-row sample of the synthetic screening source. Use the existing group-disjoint source development and holdout folds. Include professional numeric and category fields and the source-specific hiring flag. Use SDV for the copula and both neural methods, BIC-selected bounded parents for the Bayesian network and an explicit order and parent map for the empirical DAG.
- Rationale — The screening table has a complete numerical and categorical schema, enough observations for an independent 30,000-row holdout and an existing checked split. A common subset and fixed seed list keep CPU costs comparable. The source records artificial screening decisions and has no vacancy timeline, so transfer utility measures recovery of the source flag only. PRISM-AI's chronological constraints are evaluated separately on its generated release.
- Alternatives — Combining sources would introduce different grains and inconsistent label definitions. Comparing a source with uncontrolled interview transcript content would introduce additional downstream variables. Fitting the neural methods at different train sizes would confound method differences with sample size.
- Consequences — Development fits preserve Parquet samples and CatBoost model files and record their checksums in the project workspace. The protocol records the generator subset and allowed columns. Holdout scoring will use previously fitted artifacts after the development comparison and hash freeze.
- Verification plan — Reproduce the sampled subset receipt, verify that every method fits and produces the correct schema, then score both folds under the shared frozen evaluation.
- Evidence — [Comparison protocol](../reports/synthetic/v1/generator_comparison/protocol.md).

### 036 — Use the operational DAG for the 200,000-application release

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C5 Compare generators, § 5.4, evaluate the frozen source holdout and approve the release generator
- Decision — Retain the conditional operational DAG and the B6 versioned settings for C6. Use the full C5 results to support the choice of empirical conditional modeling. Carry the source experience shape through the reviewed B6 mapping. Keep the source-specific screening labels and validation probabilities within the C5 experiment.
- Rationale — The fixed DAG and the learned Bayesian network show similar distribution fidelity on the independent C5 holdout. The source has no ordering of recruitment events and no comparable censored employment targets. The operational DAG provides explicit event order, evidence gates, seat capacity and observed-outcome rules. TVAE generated a single hiring class across all five fixed seeds in this experiment.
- Alternatives — Replacing the process generator with a flat table model would discard linked operational constraints. Importing source screening probabilities would assume that the source definition of `hired` equals a confirmed employment start.
- Consequences — The frozen release input hashes remain those in the development freeze. C6 will verify the 200,000-application output, source-compatible distributions and role and stage coverage. The final plotted comparison, aggregate results and notebook remain reproducible in the project.
- Verification plan — Check holdout artifact digests, preserve both evaluation folds, validate the executed notebook and compare the release input hashes before generation.
- Evidence — [Holdout comparison and generator selection](../reports/synthetic/v1/generator_comparison/results.md).

### 037 — Validate the full release and keep the synthetic test for model assessment

- Date and phase — 2026-12-12, phase C
- Step and plan reference — C6 Release the synthetic dataset, §§ 5.2–5.4, verify relational data, source fidelity and release replay
- Decision — Publish the 200,000-application release and its manifest under `data/synthetic/v1/`. Track the Snappy Parquet through LFS. Rebuild the full release independently from the same revision. Use the training partition for the matching-feature diagnostics, correlations and source-shape comparisons. Use all partitions for schema, membership, chronology and coverage checks.
- Rationale — A full replay tests the actual release path and partition scale. Comparing compatible experience bands preserves the role mix specified by the project. The source HRMD and synthetic delay use different operational start points, so the report gives each distribution and measures. No input profile supplied evidence to justify winsorizing in-scope experience months. Binary source probes are retained as diagnostics because their labels have different meanings from the operational funnel endpoints.
- Alternatives — Comparing unstratified experience would blend distribution fidelity with intentional role and seniority proportions. Evaluating predictive models during C6 would open the final test before the phase D model selection is fixed. Checking row counts alone would miss membership or key changes.
- Consequences — The release manifest fixes the data profile, versions and file hashes for D1. The standalone report records the synthetic development limitations and the separate fairness audit population.
- Verification plan — Verify bitwise replay, actual stored split membership, capped offer occupancy, evidence cutoff, all retention states and release data access in the repository.
- Evidence — [Release manifest](../data/synthetic/v1/manifest.json) and [validation report](../reports/synthetic/v1/release/validation.md).

### 038 — Use a common stage snapshot and train-only transformations

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D1 Implement stage-aware preprocessing, §§ 5.4 and 7.1–7.2, bind the feature contract to confirmed facts
- Decision — Define a versioned list of permitted facts for each of five checkpoints. Share the cutoff and transformation logic for Parquet inputs and local inference. Use confirmation time and sequence to order events, keep IDs as join metadata, remove explicitly labeled personal text and fit separate numeric and categorical transformations on each stage's train records.
- Rationale — A score may exist after the activity occurs and before its confirmation becomes available. Preserving the confirmation date and sequence lets later assessments coexist with immutable early snapshots. Skipped stages and scoreless no-shows do not create a new prediction basis. Median imputation with a missing mask preserves useful distinctions. Separate missing and unknown category codes allow new categories during inference.
- Alternatives — Joining the latest candidate and vacancy records unconditionally would expose updated evidence to earlier predictions. Sharing one preprocessor for all stages would fit transforms against the wrong population. Treating skipped or scoreless events as observations would overstate stage coverage.
- Consequences — Feature preparation uses the immutable C6 manifest. The CLI reads model inputs only from development folds and checks release invariants separately. Explicit text masking covers recognizable labels. Proxy and fairness checks remain part of later model assessment. A separate chronological split purges shared people and vacancies before diagnostic fitting.
- Verification plan — Check late and tied evidence, skip fallback, missing and zero values, unseen categories, text pairs and temporal membership. Repeat the full development fit and compare the output hashes.
- Evidence — [Feature contract](../data/config/stage_features_v1.yml) and [preprocessing verification](../reports/models/preprocessing/v1/validation.md).

### 039 — Fix baseline comparators, selection splits and model acceptance criteria

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D2 Define baselines and evaluation protocol, §§ 6.4 and 7.2–7.5, establish comparable models and verify checkpointed execution
- Decision — Use a median dummy and Ridge for continuous outcomes and a prior dummy and regularized logistic regression for binary outcomes. Separate model selection, probability calibration and final assessment. Use stage-specific sample coverage, primary metrics and fixed eligibility and fairness thresholds. Represent smoke baseline parameters as inspectable JSON and save an atomic checkpoint per fitted model.
- Rationale — A transparent baseline gives a reliable reference at each checkpoint. Separate validation purposes keep the test cohort independent of fitting and calibration. Explicit coverage and quality requirements determine when a prediction may be shown. JSON makes deterministic prediction replay possible without a serialized code object. Checking the dataset, feature contract and preprocessor hashes protects resumption from incompatible inputs.
- Alternatives — A single pooled baseline would mix populations reached at different stages. Resuming without an input receipt could silently combine different model runs. Choosing thresholds after test results would weaken the decision protocol.
- Consequences — The full experiment will use common splits, five seeds and at least 30 classical trials per family and task. The smoke run measures preparation and baseline inference locally. A measured packet size of 512 is the starting point for the full run. Neural and classical runtime measurements will be reported for their actual estimators.
- Verification plan — Pause after a subset of model jobs, resume with intact checksums, compare against an independent run, and verify the fitted parameters reproduce scikit-learn predictions.
- Evidence — [Frozen protocol](../reports/models/baseline/v1/protocol.md) and [baseline benchmark](../reports/models/baseline/v1/validation.md).

### 040 — Pin the native training stack and the offline multilingual encoder

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.1–7.2, prepare local native dependencies, fixed text vectors and full development inputs
- Decision — Use a locked model-training dependency group and a checksum-verified project-local LLVM OpenMP runtime. Run training through native Apple Silicon libraries and use local Metal for supported PyTorch work. Pin multilingual E5 by full repository revision and load only verified Safetensors and tokenizer files. Materialize common train and selection inputs once through the verified D1 preprocessing code.
- Rationale — The macOS wheels for XGBoost and LightGBM resolve OpenMP dynamically. The project-local library preserves the owner's system setup. A pinned text encoder avoids vector changes across runs and keeps resume and vacancy text local. Common matrices preserve the same confirmed features and separate observed from potential labels. Checkpointed text shards avoid repeating completed local encoding work.
- Alternatives — A system OpenMP installation would affect the Mac outside the shared workspace. A remotely served or unpinned text model would weaken data locality and reproducibility. Fitting new text or model transformations on the final holdout would weaken the independent assessment.
- Consequences — Full development matrices and text caches remain in the current repository. Only approved source configurations and aggregate evidence enter Git at this step. Reported checks verify runtime and architecture behavior. Final selection and calibration remain dependent on the full experiments.
- Verification plan — Check imports, native fit and prediction, Optuna SQLite restoration, CPU and Metal gradients, E5 local similarity, asset hashes and the ten development matrix files.
- Evidence — [Local training setup and input manifests](../reports/models/training/v1/environment.md).

### 041 — Apply the owner's scope through phase I

- Date and phase — 2026-12-12, phase D
- Step and plan reference — Owner's scope clarification during D3, §§ 14–16, define acceptance scope
- Decision — Complete phases A through I in the planned order and use the product acceptance criteria at the end of I4. Phase J and its separate documentation package are outside the approved scope.
- Rationale — The owner requested the complete product and local acceptance while excluding the separate documentation phase. Step-level evidence, model cards, release records and the English decision and result logs remain required by their own phases.
- Consequences — Phase J remains visible for reference. Final checks use the phase A–I artifacts and acceptance requirements.
- Verification plan — Check the introduction, roadmap and final acceptance sections for a consistent I4 endpoint.

### 042 — Preserve resumable full studies and compare only supported outcomes

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.3–6.4 and 7.1–7.4, verify classical, neural and additional comparison paths
- Decision — Precompute the 30 unique parameter sets for each classical task and persist their Optuna status. Refit selected parameters with five seeds. Store neural optimizer and epoch state in an atomic checkpoint. Use the earliest eligible vacancy snapshot before effective acceptance for vacancy forecasts, and compare skills on the separately reviewed B5 evidence corpus.
- Rationale — A fixed search schedule gives an exact restart path and leaves an inspectable set of trials. Saving both the neural epoch and optimizer state permits continuation of the same training run. Vacancy-grain predictions avoid repeating final costs across applications. The B5 corpus has explicit professional skill annotations. Survival metrics require sufficient observed exits and censoring in the evaluation fold.
- Alternatives — Adjusting the survival threshold after observing a marginal sample count would change the frozen protocol. Using later vacancy records would make duration and cost comparisons dependent on information that arrived after the forecast. Resampling new trial configurations after interruption would make resumed results incomparable.
- Consequences — Trial, seed and checkpoint results are stored with their input and artifact hashes. D3 diagnostics preserve the development fold restriction. Comparison of the final synthetic test remains inside the later fixed model evaluation.
- Verification plan — Resume all four classical offer studies, verify the five refits, resume neural checkpoints and reproduce vacancy, ranking, temporal, matching and survival diagnostics from the local manifests.
- Evidence — [D3 development checks](../reports/models/training/v1/development_checks.md).

### 043 — Publish model diagnostics from verified selection predictions

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.2 and 7.5, generate aggregate per-run diagnostics and comparisons
- Decision — Generate model diagnostics from the hash-verified selection predictions, using aggregate bins for continuous outcomes. Keep the masked observed-outcome evaluation distinct from the potential-outcome metrics and generate paired stage comparisons on common applications.
- Rationale — A single report run can reproduce the plots, role metrics, seed comparisons and ranking curves from the fitted artifacts. Explicit support counts capture the effect of missing outcome labels and the measured stages. The input restriction preserves the final holdout for the fixed model evaluation. Comparing the saved weighted score to an independent recomputation within four units of machine epsilon accounts for float32 rounding.
- Consequences — Incomplete comparison reports are available in the project-local scratch directory with pending counts. The report index links only to a complete comparison. Individual model inputs and predictions remain in the local experiment directories.
- Verification plan — Recompute the selection rank scores against the shared NDCG implementation, render checked model outputs and confirm that the final report rejects an incomplete roster.

### 044 — Replay outcome metrics and fit selection before publishing the D3 comparison

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.1, 7.2 and 7.5, audit completed fit receipts
- Decision — Verify Optuna parameters against the scheduled trials, check the winning trial and neural checkpoint from their histories, and replay primary metrics against the verified selection-fold outcome arrays.
- Rationale — Artifact hashes establish byte integrity. Recomputing target support and metrics confirms that the bytes belong to the specified model, stage and outcome cohort. Separate observed-outcome masks preserve the head-specific denominators, including roles with no measured outcome.
- Consequences — Reports require consistent input receipts, class and role support, exact seed refits and valid fitted histories. Seed summaries cover each multihead model outcome. Only the frozen development matrices are required to replay the metrics.
- Verification plan — Audit the live completed roster, check the observed-outcome fixture and cover inconsistent role scores and invalid early stopping with regression tests.

### 045 — Evaluate combined efficiency on the same confirmed vacancy snapshot

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.3–6.4 and 7.2, join model efficiency components and historical references
- Decision — Evaluate quality, cost and duration predictions on the same application snapshot selected by the vacancy forecast protocol. Use the canonical efficiency formula and use the training ledger for cost and duration references. Index availability intervals for the synthetic RUB ledger and evaluate each reference at the original snapshot instant.
- Rationale — The same snapshot ties the quality projection to the same vacancy evidence as both forecasts. Interval lookup reproduces the canonical reference while avoiding repeated scans of the complete training ledger. Later expense confirmation, offer revocation and employment start can change the reference after they are available. Distinct synthetic potential and observed outcomes expose their actual evaluation support.
- Consequences — D3 reports show both targets, component medians, historical coverage, backoff level and five-seed prediction spread where available. The complete report requires all scheduled MTL seeds. The selection experiments use pre-calibration quality forecasts.
- Verification plan — Match indexed references to the direct evaluator, cover delayed evidence and lookback boundaries, and independently recompute offer efficiency from the stored model components.

### 046 — Pair individual model outcomes across neighboring checkpoints

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.4 and 7.2, compare matched outcome predictions and coverage
- Decision — Align every outcome with the confirmed matching cohort and verify that labels stay identical across stage snapshots. Calculate matched MAE, RMSE, Brier, PR-AUC and calibration-error changes with the same application draw for each pair of forecasts.
- Rationale — Comparing metrics on shared applications controls differences in stage coverage. A common bootstrap draw retains paired uncertainty. Scoring each head exposes changes that can be hidden by the weighted Q average.
- Consequences — The report includes paired intervals, all-available stage metrics and the original Q evidence. Positive deltas indicate improvement. Binary calibration uses ten fixed bins on pre-calibration probabilities. Single-class bootstrap draws are excluded from the PR-AUC interval and its valid draw count is reported.
- Verification plan — Match the original Q intervals, check all target support counts and prediction provenance, and reject conflicting stage labels and non-neighboring comparisons.

### 047 — Run the full MLP comparison on the CPU alongside Metal training

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, run the direct MLP comparison on local resources
- Decision — Assign all 25 direct MLP fits to one low-priority CPU worker. Keep the transformer runner on Metal. Load the validated E5 shards into one reserved vector matrix in manifest order and record the device with each fit.
- Rationale — A two-epoch pilot on all 140,000 matching training applications took 38.44 seconds and both existing model runners continued. A single CPU worker can progress the MLP schedule in parallel. The new vector loader reduced its measured peak memory footprint and retained the exact original key and vector hashes.
- Consequences — The MLP uses the same feature inputs, architecture, optimizer, batch size, seeds and selection fold prescribed by the protocol. Checkpoints retain their device and input receipts. The inventory checks that the seeds for each stage and model family use the same device.
- Verification plan — Confirm exact E5 vector and key equality, compare loader memory, check the new runner and validate completed CPU fits through the canonical D3 inventory.

### 048 — Benchmark matching on full resume and vacancy documents

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, compare lexical matching with local multilingual embeddings
- Decision — Evaluate full synthetic resume–vacancy document pairs from the confirmed matching snapshot. Use the existing mandatory-evidence states as labels and report graded vacancy ranking. Fit TF-IDF and the linear SVM on train, use the pinned E5 cache, and set thresholds using only train.
- Rationale — The B5 benchmark checks explicit evidence excerpts. The complete document benchmark measures how the same approaches handle longer role-specific texts, partial evidence and the ranking of applications within each vacancy. Grouping unobserved outcomes with mismatches would overstate negative class support.
- Consequences — Metrics include resolved evidence classes, missing-text coverage, role families and a subgroup with resume text unseen during training. Text identity overlaps are recorded because synthetic vacancies can share requirement templates. The final synthetic holdout remains reserved for the fixed evaluation.
- Verification plan — Verify the fixed label vocabulary and document keys, compare batched NDCG against the existing vacancy evaluation, and check all coverage counts and the reproducible text-model artifact.

### 049 — Fit a baseline on each available observed outcome

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, supply baseline comparators for the observed-label experiment
- Decision — Fit the existing dummy, logistic and Ridge baselines separately for observed outcomes, using the frozen stage features and the availability mask for each target. Require both baseline manifests in the completed comparison.
- Rationale — Observed post-hire measurements have different support for each target. A baseline fitted on available labels uses the same information and evaluation rows as the corresponding neural head. Comparing that head to a baseline fitted on potential outcomes would change the prediction task.
- Consequences — The report records the labeled train and selection counts per target. Observed Q comparisons use rows with all four measured components, and observed outcomes have their own metric series.
- Verification plan — Replay portable model predictions on labeled rows, verify role coverage and preserve the frozen potential baseline results exactly.

### 050 — Measure how alternative quality weights change vacancy rankings

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 6.2 and 7.2, fit and assess the three alternative quality formulas
- Decision — Retain all stage-specific Ridge fits for the alternative formulas. Evaluate regression and ranking against each formula's own target and keep the comparison against canonical Q. Compare the set of highest-scoring applications with the canonical model within vacancies that have at least two applications. Apply the same comparison to reweighted MTL forecasts.
- Rationale — Each formula defines a different regression target. A common relevance scale shows how rankings compare with the application's selected formula. Comparing the full leader sets captures changes to a vacancy's first position and treats ties independently of application order.
- Consequences — The report shows the number of comparable vacancies, changes to the leader set, disjoint leader sets and alternative relevance curves. The fitted research artifacts stay in the project-local experiment directory.
- Verification plan — Reopen each alternative Ridge artifact, replay its regression and ranking, cross-check leader sets directly and test tied scores and singleton vacancies.

### 051 — Stage the complete comparison before registering it

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, §§ 7.2 and 14, generate and register the complete comparison
- Decision — Render the full comparison into a unique directory under `.local/d3/reports/`. Publish the directory after writing its checksum manifest and prepare the index update under a publication lock. Restore the staged directory if replacing the index fails.
- Rationale — The comparison can take several minutes to render. Staging keeps an interrupted render available for inspection and lets a fresh attempt reuse the intended report ID. Preparing the index before moving the directory keeps the publication recoverable when the index cannot be written.
- Consequences — The tracked report tree gains the complete report directory in one move. Existing report IDs are rejected, and the index serializes publication from local report processes.
- Verification plan — Exercise a failed index update, verify that the staged files survive and check that retrying publishes exactly one link in the D3 index section.

### 052 — Measure the observed-outcome transformer on the CPU after MLP

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.2, assess local training throughput for the observed labels
- Decision — Run a two-epoch CPU pilot on the full observed offer cohort. Queue the continuation behind the current MLP worker and require its 25 expected receipts before starting.
- Rationale — A completed pilot will measure the CPU runtime and produce a comparable outcome artifact. Waiting for the existing CPU neural worker to finish lets the pilot use its slot while the main Metal schedule proceeds.
- Consequences — The CPU checkpoint is kept in a separate local pilot directory. Device assignment for the full observed schedule can be decided from a completed run.
- Verification plan — Verify the pilot receipt, observed cohort sizes, saved epochs and optimizer state. Resume with the same hashes and settings.

### 053 — Route development training and evaluation through the project CLI

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3 Compare recruitment models by stage, § 7.5, expose the training and evaluation commands
- Decision — Map `train classical`, `train neural` and `evaluate` to the existing fitters and report generator. Keep the existing `train` options for the D2 baseline benchmark.
- Rationale — The project CLI provides a single place to discover the experiment commands. Direct delegation gives both entry points the same checkpoint, cohort and report publication checks.
- Consequences — Training continues to save resumable local receipts. `evaluate` creates a new report ID, and its full mode registers only a verified complete development report.
- Verification plan — Check command help, resume a classical study and a neural checkpoint, and run evaluation with a checked incomplete roster in both report modes.

### 054 — Continue product work with model-dependent checks deferred

- Date and phase — 2026-12-12, phases D–I
- Step and plan reference — § 14, pause the D3 training queue and begin the independent E1 work
- Decision — Follow the owner's revised implementation order. Stop active training and its pending supervisors, preserve the local artifacts, and carry out the independent work in stages E–I. Leave phase J outside the scope.
- Rationale — Local recruitment operations, storage, UI and integration contracts can be built while the owner reserves a separate window for training. Preserving checkpoints keeps finished work reusable.
- Consequences — D3 and the model-dependent deliverables and acceptance checks remain open. The existing training inputs, results and checkpoints remain in the project-local directories.
- Verification plan — Identify the training processes, verify their termination and check that completed manifests and resumable checkpoints remain present.

### 055 — Bind the local API to a native session and lock each profile

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue, §§ 2.3 and 8.1, prepare profile startup and the native API transport
- Decision — Use a fresh bearer credential per launch and attach it in the Tauri bridge. Keep the API on an inherited IPv4 loopback socket and expose only fixed local API paths to the app window. Prepare the database under an exclusive profile lock and take a SQLite snapshot before upgrading an existing profile.
- Rationale — The native bridge can isolate the credential from browser storage and apply a fixed destination. The lock prevents two processes from migrating the same profile. The snapshot keeps a recovery copy if an existing schema cannot be upgraded. [Tauri IPC](https://v2.tauri.app/develop/calling-rust/) · [OWASP REST access and request limits](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html)
- Consequences — The health and readiness probes report technical state over loopback. The business API requires the native session and bounds request size and rate. SQLite continues enforcing foreign keys and the desktop can report a startup failure to the operator.
- Verification plan — Check a clean launch and restart, failed migration recovery, duplicate profile access, authorization, origin and oversized request handling, and the native path filter.

### 056 — Persist job attempts and commit job results with local writes

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue, § 8.2, persist queue state and expose operator controls
- Decision — Extend the existing job table with referenced inputs, a result and an attempt counter. Reserve each local action's idempotency key in the same transaction as its update. Claim work in a single statement and bind its progress and completion to the attempt that claimed it.
- Rationale — The work and its recorded result can commit together, even after a lost UI response. An obsolete worker attempt cannot commit after cancellation or restart. A persistent queue also lets the operator see interrupted work and retry it.
- Consequences — Migration `0002` preserves the original job rows and records a recovery snapshot on upgrade. Jobs left running are marked as interrupted when the service starts. The desktop lists saved jobs, progress and safe error messages and offers cancel and retry actions.
- Verification plan — Upgrade a real `0001` profile, retry an interrupted action, check idempotent replay and cursor scope, and verify that cancelled work cannot commit a local write.

### 057 — Keep vacancy criteria immutable and record vacancy lifecycle events

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E1 Implement local persistence API and job queue and E2 Build the recruiter workspace, §§ 2.1–2.3 and 9.2, connect the first domain service and its workspace
- Decision — Create the vacancy and requirement version 1 together. Apply later requirement edits as new versions using the expected previous version. Record opening and closing separately from archival state, and require open vacancies to be paused or closed before archiving.
- Rationale — Existing applications need a stable requirement version. A separate archival state keeps administrative visibility independent from dated hiring events. Server-side Unicode search and scope-bound cursors give the same filtered results after reopening the profile.
- Consequences — The workspace can create and edit vacancy metadata, change status, archive and restore records, and read the requirement history using the native session.
- Verification plan — Replay the same creation key, reject an altered replay and stale requirement version, exercise the status and archive transitions, and reopen the profile to confirm the persisted state.

### 058 — Enforce the application lifecycle on the server

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E2 Build the recruiter workspace and application flow, §§ 2.1 and 9.3, persist candidates, applications, contacts and tasks
- Decision — Use one application per candidate and vacancy, bind it to the selected criteria version and update its revision and stage history in one transaction. Require a confirmed assessment before completing an applicable stage and an accepted offer before recording a hire. Preserve the revision associated with each stage event.
- Rationale — Server-side guards give every interface the same rules and preserve the histories of separate vacancies. Explicit offer acceptance keeps timing and hiring analyses grounded in recorded events. Candidate lists return a summary, and the detail endpoint returns the contact information needed for that candidate.
- Consequences — The API can register candidates, applications, contacts, expert assessments and recruiter tasks. A conflicting command keeps the existing record and history. Archived applications retain their stage and can be restored.
- Verification plan — Create two applications for the same synthetic candidate, exercise stale revisions, an applicable assessment, a permitted skip, accepted offer and hire, and verify contact and task associations.

### 059 — Share recruitment actions across the workspace and keep candidate notes versioned

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E2 Build the recruiter workspace and application flow, §§ 9.1–9.3, connect the overview, lists and record details
- Decision — Reuse the application and task forms in the main lists and linked vacancy and candidate views. Fetch overview totals from one server snapshot and apply vacancy, stage and date filters to the same application. Keep candidate notes in a separate table with an optional application link checked against the owning candidate and protected by an expected revision.
- Rationale — Shared forms apply the same rules wherever a recruiter acts. A single snapshot and application-scoped filters preserve counts and attribution for candidates with multiple applications. Revisions prevent one note edit from silently overwriting another.
- Consequences — The overview shows both unique candidates and applications, with dated contact and task windows. Notes retain the recorded author, date and source and stay available when records are archived.
- Verification plan — Check linked workflows with two applications, stale note changes, contact and task counts, database migrations, the generated API contract and the desktop build.

### 060 — Bound local parsing and pin the Tesseract language data

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E3 Implement reviewed resume and vacancy imports, §§ 4.1–4.2, validate file formats and extract source material
- Decision — Use the project-managed Python runtime for PyMuPDF, python-docx, openpyxl and Tesseract. Pin the Russian and English language files with SHA-256 checks and download them under the repository. Limit PDF input to 30 pages, OCR to 10 seconds per page, text to 200,000 characters and tables to 500 rows and 60 columns per file.
- Rationale — A bundled OCR engine keeps recognition local and provides page confidence. Explicit resource limits keep malformed or unusual files from consuming unbounded memory and processing time. Format and archive checks reject ambiguous inputs before extraction. [Tesseract Python bindings](https://pypi.org/project/tesserocr/) · [Official language data](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0)
- Consequences — Desktop setup can verify the same language files on a subsequent run. The import parser exposes stable error codes and page-level OCR metadata. Extraction returns material for review.
- Verification plan — Parse synthetic text, DOCX, PDF, CSV and XLSX files. Check English and Russian OCR on an image-only PDF, and check encrypted, malformed, empty and over-limit inputs.

### 061 — Keep import drafts private and confirm each selected record transactionally

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E3 Implement reviewed resume and vacancy imports, §§ 4.1–4.2, upload, review, confirm and reopen imported records
- Decision — Open the native file picker in the desktop bridge and submit only its selected files through the authorized loopback API. Keep original bytes in the private profile and preview data separate from live records. Confirm selected rows using per-row savepoints, then commit the job receipt, remaining draft and published rows together. Match resumes by normalized contact or SHA-256 subject to operator confirmation. Key vacancy rows by their external code or normalized title, role family, department and location, scoped to the import kind. Repeat an unchanged row as a skip.
- Rationale — Review preserves the operator's control over extracted facts and the identity of the record. File and request receipts keep replays from creating duplicate records. Savepoints allow a valid selection to remain usable when another selection needs correction.
- Consequences — The import screen shows per-file and per-row issues, supports adjustment of columns per file, retains unfinished drafts on interruption and links confirmed results to their cards. Reviewed originals use random private keys. Updating vacancy criteria adds a requirement version and preserves the applicable stages.
- Verification plan — Exercise mixed valid and damaged uploads, duplicate confirmation, explicit matching, linkage to an open vacancy with a pinned version, repeated and changed table imports, discard and retrieval of a checked original.

### 062 — Version professional criterion evidence independently of hiring predictions

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E4 Integrate local predictions and explanations, §§ 6.1 and 9.3, implement professional matching and criterion comparison
- Decision — Bind each verification to an application and a vacancy requirement version. Record the recruiter, source, basis and optional exact passage from a reviewed document. Compute relevant months over the union of confirmed periods. Use the already locked offline multilingual E5 encoder for professional text similarity and keep that component separate from proof of a qualification. Preserve explicit match snapshots with weights, evidence identifiers and the encoder version.
- Rationale — The same candidate can satisfy one vacancy's criteria and need further verification for another. Evidence provenance makes the matrix auditable. The local comparison can use established matching definitions while training for the future outcomes remains deferred.
- Consequences — Changing a criterion, weight or input yields a distinguishable matching result. A zero-weight mandatory criterion remains visible. Missing proof or a missing text encoder produces an unknown component where applicable. Weight changes apply to the vacancy's organization, and prior snapshots retain their original weights.
- Verification plan — Check overlapping experience, mandatory zero-weight criteria, distinct applications, stale evidence, matching filters, comparison scope, weight changes, immutable history and one offline text comparison.

### 063 — Use dated recruitment facts and explicit expense coverage for operational reports

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E5 Add recruitment analytics and chart exports, §§ 6.2–6.5 and 9.4, record observations and aggregate local reports
- Decision — Record post-hire observations against a confirmed start and preserve revisions. Keep expense corrections and explicit coverage by vacancy, and compute the cost per hire over starts from the same covered vacancies. Fetch official Bank of Russia XML only on request and retain the requested date, effective date, nominal-adjusted rate and source. Use one query and cutoff for the table, charts and downloads.
- Rationale — Dated evidence supports reconstructing the original reporting cutoff after a later correction. Coverage distinguishes a complete zero-expense ledger from missing entries. The official dated rate and its provenance keep the conversion reproducible. [Bank of Russia XML feed](https://www.cbr.ru/development/sxml/)
- Consequences — Reports can show observed outcomes, recorded time and costs, matching coverage and explicit scenario values while training remains deferred. Unfinished observation windows and missing cost or reference data remain unknown. CSV, PNG and PDF can be saved through the main window's native file chooser.
- Verification plan — Test the three-vacancy cost cohort, distinct calendar timing metrics, post-hire maturity and corrections, dated currency conversion, checked export bytes and the frontend and native builds.

### 064 — Authenticate portable backups before opening an isolated restored profile

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E6 Add data export backup and recovery, § 11, implement the snapshot format and verified restoration
- Decision — Freeze profile writes with a SQLite reservation while taking a SQLite Backup API snapshot and pinning referenced attachment bytes. Encrypt the portable bundle with streaming AES-256-GCM and an scrypt-derived key, using a fresh salt and nonce. Restore into a new private directory after checking authenticated data, allowed relative paths, hashes, database integrity and a trial migration. Publish completed files atomically.
- Rationale — The snapshot and its references describe one point in time. Authentication covers the header and the content and allows interrupted writes to remain unpublished. A new directory keeps the active profile available during validation. [Python SQLite backup](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup) · [Authenticated encryption](https://cryptography.io/en/latest/hazmat/primitives/symmetric-encryption/#cryptography.hazmat.primitives.ciphers.modes.GCM)
- Consequences — Backups can include the current SQLite data, originals and unfinished import drafts. The format records its schema revision and every file's byte size and SHA-256. A password alone does not mark a restore ready to use.
- Verification plan — Restore a synthetic profile with a linked original, compare original bytes and database IDs, reject incorrect passwords and altered content, and verify cancellation keeps previous copies available.

### 065 — Separate backup validation, profile activation and personal-data erasure

- Date and phase — 2026-12-12, phase E
- Step and plan reference — E6 Add data export backup and recovery, § 11, connect desktop storage controls and local export
- Decision — Issue single-use password handles in session memory. Use native file dialogs and atomic transfers for portable copies. Switch to a verified profile through a persisted selection after explicit confirmation and restart. Cascade personal-data deletion from an archived candidate, remove linked artifacts and invalidate local export packages containing the deleted record.
- Rationale — Persistent job inputs can be inspected or restored without a reusable password. Keeping activation separate preserves a usable profile during validation. Explicit selection and field mapping make the export suitable for review before external use.
- Consequences — Storage controls expose disk usage, encrypted copies, verified restoration and cache cleanup. Exports use stable external identifiers and a manifest. The deletion audit records its type and outcome without candidate details. Copies previously saved by the owner retain their original content.
- Verification plan — Exercise export and linked original bytes, password handles, encrypted download and reupload, explicit selection of a restored profile, old profile availability and erasure of only the selected candidate and its artifacts.

### 066 — Pin Horilla 2.5.0 and constrain external requests to verified contracts

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F1 Pin external service contracts and fixtures, §§ 7.6 and 10.1–10.3, record provider contracts and perform the initial probes
- Decision — Use only the documented hh.ru public vacancy operations. Pin the current Horilla release by tag, Git revision and archive SHA-256 and run it on loopback with a separate project-local Python environment and SQLite database. Use Horilla's versioned REST routes. Keep provider responses to a whitelist and defer sending Cloudflare explanation payloads until a trained bundle exists.
- Rationale — The public hh.ru boundary keeps employer and resume access out of the connector. A pinned, isolated Horilla database supports real API tests on artificial records. The live Horilla probe showed that a failed create response can follow a committed write, so later retries need to reconcile remote records.
- Consequences — Horilla recruitment writes supply a calendar date explicitly. Creating a candidate application requires an email and PDF resume. Stage updates use PUT. Unsupported entity transfers retain the local export path. [Horilla release](https://github.com/horilla/horilla-hr/releases/tag/2.5.0) · [HeadHunter OpenAPI](https://api.hh.ru/openapi/en/redoc) · [Cloudflare Gateway logging](https://developers.cloudflare.com/ai-gateway/observability/logging/)
- Verification plan — Record public search status and local Horilla health, login, list, create and stage-update statuses. Keep only synthetic fixtures in Git.

### 067 — Save dated public market samples and review selected listings before import

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F2 Integrate hh.ru vacancy search, §§ 10.1–10.2, provider configuration, snapshot queries, comparison and import review
- Decision — Use fixed public vacancy endpoints and a configured contact header. Map query and synonyms to `text`, region to `area`, role to `professional_role`, minimum salary and currency to `salary` and `currency`, and the three work filters to `employment`, `schedule` and `work_format`. Page within the published 2,000-result depth and save up to 60 deduplicated details per capture.
- Reason — A dated sample can be retained across refusals and compared with the current criteria on an internal vacancy. Restricting salary aggregates to at least 30 complete gross RUB ranges avoids combining incompatible values. An opt-in timer refreshes a previously saved query while the local service runs and starts a new interval on restart. The import uses the existing editable review and leaves the internal vacancy list untouched until confirmation.
- Verification — [Public API contract](https://api.hh.ru/openapi/redoc) and [market workflow test](../tests/test_market_integration.py).

### 068 — Keep integration credentials in the profile-bound macOS Keychain entry

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3 Configure Cloudflare settings and F4 Prepare Horilla credentials, §§ 7.6 and 10.3, native credential boundary
- Decision — Store one Keychain item per integration and local profile. Bind its value to the saved Horilla origin or Cloudflare account and gateway pair. The desktop command can report availability, replace or delete the item, and supply the credential to a fixed loopback route. The service verifies the configured target again before attaching the credential to the external Authorization header.
- Reason — An address change must require a new credential choice. Background work, persisted settings, application reports and normal desktop responses can run with no access to the secret. Diagnostics are explicit and the Cloudflare probe consists of a fixed synthetic message with request logging and caching disabled.
- Verification — [Apple Keychain Services](https://developer.apple.com/documentation/security/keychain-services), [Cloudflare Workers AI endpoint](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/) and [connection boundary test](../tests/test_integration_connections.py).

### 069 — Map a reviewed local export to private Horilla recruitment records

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F4 Add the optional Horilla export adapter, § 10.3, scope, confirmed fields, dependency order and retries
- Decision — Use the same local record selection as the CSV/JSON export. Require an explicit Horilla company, position and starting date, show the projected payload and recheck its digest both on confirmation and immediately before the background job sends it. Create unpublished recruitments first. Horilla stores the candidate and application as a single candidate row scoped to the recruitment. Transfer only the opted-in name, email, supported stage and original confirmed PDF. Select the document from saved originals and verify its checksum before sending.
- Reason — Horilla 2.5.0 can commit before returning an error. A local vacancy ID in the unpublished description and an application ID in the resume filename allow recovery from an ambiguous response. Database links are scoped to the destination and cascade when the corresponding local records are removed. Existing unmarked remote records are left alone. Known links keep retries safe, and unsupported stages, requirements, history, notes and optional records can travel through the separate file export.
- Verification — [Lifecycle and retry checks](../tests/test_horilla_export.py) and [Horilla release 2.5.0](https://github.com/horilla/horilla-hr/releases/tag/2.5.0).

### 070 — Make profile backup removal explicit and limited to one managed copy

- Date and phase — 2026-12-12, phase G
- Step and plan reference — G1 Verify storage and retention, §§ 8 and 11, selection, removal and restart
- Decision — Enable SQLite secure deletion for normal profile connections and add confirmed deletion of one completed encrypted backup from the active profile. Keep the same idempotent request protocol as other profile actions. Treat downloaded copies and records exported to another application as separately managed destinations.
- Reason — Candidate erasure should cover linked local snapshots and originals. Backup removal is a separate owner decision. The storage screen can identify and remove one retained file without altering a restored profile or a separately saved copy.
- Verification — [Local profile tests](../tests/test_local_profile.py) and [storage workflow test](../tests/test_storage_workflows.py).

### 071 — Verify profile migrations on a copy before replacing the database

- Date and phase — 2026-12-12, phase G
- Step and plan reference — G3 Verify interrupted operations and recovery, §§ 11–13, automatic migration and rollback
- Decision — Preserve a dated SQLite Backup API snapshot, run Alembic against a private temporary sibling using an explicit configuration path, verify the resulting revision and integrity, and publish with atomic replacement. Open a fresh SQLite connection for each checkout so a pool cannot reuse the pre-replacement database.
- Reason — An interrupted migration can write to the temporary database without affecting the active one. The recovery snapshot remains available after failures and successful retries. The same Alembic entry point can run inside the packaged service.
- Verification — [Migration and recovery tests](../tests/test_local_profile.py), [job recovery tests](../tests/test_local_jobs.py) and [backup verification tests](../tests/test_profile_backup.py).

### 072 — Isolate production acceptance inputs and preserve loadable release build tools

- Date and phase — 2026-12-12, phase H
- Step and plan reference — H1 Add full-system acceptance fixtures, §§ 12.1–12.3, production compilation and independent test profile
- Decision — Generate engineering acceptance inputs inside a new named run directory and start the production shell with an isolated profile root and selection pointer. Keep release stripping disabled for the pinned Rust 1.97 build, including its procedural macros.
- Reason — Repeatable synthetic inputs and separate profile roots protect the original application data. On this Mac, the initial release build failed when the loader rejected misaligned LINKEDIT data in stripped macro libraries. The release binary built after changing the strip settings with the compiler and macOS deployment target held constant.
- Evidence — [Acceptance matrix](../reports/acceptance/independent-v1.json), [synthetic input generator](../scripts/acceptance_inputs.py) and [Rust compiler issue 157750](https://github.com/rust-lang/rust/issues/157750).

### 073 — Reuse record operations for confirmed list actions and filtered exports

- Date and phase — 2026-12-12, phase H
- Step and plan reference — H3 Fix independent acceptance gaps, §§ 9.1, 9.5 and 12.3, list workflows
- Decision — Add confirmed page selection for reversible archive actions or completion of open tasks. Iterate the active query with its own page cursor for a filtered CSV export and pass stable selected IDs to the existing export queue.
- Reason — Single-item validation and application revision checks remain in force for each selected row. Exact task IDs allow a filtered task export to include only selected tasks even when they have no linked vacancy or candidate.
- Evidence — [List workflow component](../apps/desktop/src/ListActions.tsx), [recruitment scope test](../tests/test_local_matching.py) and [selection export test](../tests/test_storage_workflows.py).

### 074 — Avoid acquiring a SQLite write reservation while the job queue is empty

- Date and phase — 2026-12-12, phases H and I
- Step and plan reference — H3 and I2, § 8.2, idle background queue during local matching
- Decision — Locate queued work with a read before trying to claim it. Preserve the state check in the conditional write that acquires the job.
- Reason — An idle worker polls periodically. Its claim attempt should leave SQLite writes available when it finds no work, particularly during the first local encoder load. The guarded write handles cancellation and competing claims after the read.
- Verification — [Queue recovery and idle-write test](../tests/test_local_jobs.py).

### 075 — Package the independent application in a versioned local acceptance bundle

- Date and phase — 2026-12-12, phase I
- Step and plan reference — I1 Package the standalone arm64 app, § 13, frozen Python process, immutable resources and local signing
- Decision — Use a locked PyInstaller onedir service with no separately installed Python at runtime. The Tauri shell starts the child, receives the loopback port and session through a private pipe, and closes its input on exit. Keep application resources separate from the profile and use local ad hoc signing. Store acceptance builds without forecast models and file manifests in versioned directories under `dist/acceptance/`. The published release path requires the approved D6 bundle and stage-specific inference.
- Reason — First-run import, recruiter operations, E5 text matching, storage and integration settings can be verified independently of forecast weights. Include versioned metric definitions, outcome rules, the pinned encoder and its local package data, Alembic migrations and both OCR packs. Divert Python multiprocessing children using the PyInstaller bootstrap before parsing the service arguments.
- Evidence — [Build command](../scripts/build_macos.sh), [native ownership](../apps/desktop/src-tauri/src/runtime.rs), [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html) and [frozen multiprocessing behavior](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#multi-processing).

### 076 — Verify the frozen service and profile recovery under a Finder-like environment

- Date and phase — 2026-12-12, phase I
- Step and plan reference — I2–I4, §§ 12.3 and 13, isolated packaged acceptance and rollback
- Decision — Start the actual packaged API and desktop binaries with a reduced macOS PATH and no development Python or dynamic-library overrides. Use distinct profile roots for the fresh run, schema update, rollback copy and native process check. Recompute bundle hashes after the workflow.
- Reason — The isolated process can prove that the application owns its local service and needs only its packaged resources. A separate rollback profile can restore the verified earlier snapshot while leaving the rejected database and its recovery files available for inspection.
- Evidence — [Frozen bundle acceptance command](../scripts/verify_macos_bundle.py) and `.local/logs/i2-frozen-v5.log`.

### 077 — Require structured synthetic output from the Cloudflare connection check

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, optional connection check before the forecast models are available
- Decision — The explicit Cloudflare diagnostic requests non-streaming JSON Mode with a constant synthetic prompt and expects exactly one status field. It reports a returned cache hit, invalid JSON result and rate limit separately. Existing per-request logging and cache controls remain in effect.
- Reason — A successful HTTP response confirms connectivity. The expected structured payload also checks that the configured route supports the response format intended for future explanations. Gateway-wide configuration and live credentials can be verified separately.
- Evidence — [Workers AI JSON Mode](https://developers.cloudflare.com/workers-ai/features/json-mode/), [AI Gateway logging](https://developers.cloudflare.com/ai-gateway/observability/logging/), [AI Gateway caching](https://developers.cloudflare.com/ai-gateway/features/caching/) and [integration contract test](../tests/test_integration_connections.py).

### 078 — Allow manual Cloudflare diagnostics with explanations disabled

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, credentials and the explicit synthetic probe
- Decision — Make the manual diagnostic available once a destination and Keychain entry are set, independent of the cloud explanation switch. Show where to enter the account and gateway IDs and provide explicit links to the Cloudflare gateway dashboard and logging documentation. The native opener accepts only named pages mapped to fixed URLs.
- Reason — A developer can confirm the proposed connection before enabling forecast explanations. The manual probe still requires a destination-bound credential and sends its fixed synthetic test input. Connecting from the settings screen keeps credentials in the macOS Keychain.
- Evidence — [Connection test](../tests/test_integration_connections.py) and [Cloudflare REST authentication](https://developers.cloudflare.com/ai-gateway/usage/rest-api/#authentication).

### 079 — Keep integration drafts mounted and import a private Cloudflare settings file

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, integration settings and credential setup
- Decision — Keep the settings form mounted after saves and allow credential drafts before the destination is configured. Refresh Keychain status when the saved destination changes and clear the token input after a successful save. Add explicit native `.env.local` import through the development launcher. Pass only public destination IDs to the local settings API and store the token in the existing destination-bound Keychain entry.
- Reason — The operator can enter the settings and token in either order, keep the draft through a failed write, and import existing credentials from a local editor. The explicit import applies to the profile chosen for that launch, and the separate connection check controls when Cloudflare receives a request.
- Evidence — [Settings form](../apps/desktop/src/Settings.tsx), [credential form](../apps/desktop/src/IntegrationCredentials.tsx), [native file import](../apps/desktop/src-tauri/src/cloudflare_env.rs) and [developer launcher](../scripts/dev.sh).

### 080 — Declare the native integration commands for the main window

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F2–F4, §§ 7.6 and 10.1–10.3, provider controls in the desktop shell
- Decision — Declare the actual native invoke commands in the Tauri app manifest and grant each permission in the local main-window capability. Check that these declarations match the dispatcher in the contract suite.
- Reason — A credential field could be edited while the window was denied permission to save it. The same mismatch affected integration diagnostics, the Horilla directory and export, and the public vacancy link opener. Explicit per-command permissions retain the main-window boundary.
- Evidence — [App manifest](../apps/desktop/src-tauri/build.rs), [main window capability](../apps/desktop/src-tauri/capabilities/default.json), [contract test](../tests/test_api_contract.py) and [Tauri capability documentation](https://v2.tauri.app/security/capabilities/).

### 081 — Refresh the local acceptance app after the desktop permission fix

- Date and phase — 2026-12-12, phases F and I
- Step and plan reference — F3 and I1–I2, §§ 7.6 and 13, signed local app and Cloudflare setup
- Decision — Rebuild the Tauri application from the permission fix and reuse the frozen service from the immediately preceding local build after checking the source diff. Sign and inventory the new arm64 bundle in a separate acceptance directory.
- Reason — The intervening changes touched desktop permissions, tests and project records. The frozen service and resources still match that source. The new bundle can be verified against its own profile and manifest while earlier paths remain available.
- Evidence — `.local/logs/cloudflare-arm64-v7-build.log` and `dist/acceptance/arm64-independent-v7/manifest.json`.

### 082 — Default the selectable Cloudflare model to Gemma 4

- Date and phase — 2026-12-12, phase F
- Step and plan reference — F3, § 7.6, model selection and synthetic connection check
- Decision — Store an approved Workers AI model ID in the profile settings. Default new and existing profiles without a saved preference to `@cf/google/gemma-4-26b-a4b-it` and retain the existing Llama model as an explicit choice. Run the diagnostic with the saved model, report the model tested, and disable Gemma thinking for the short JSON probe.
- Reason — The operator requested Gemma as the default. A saved preference lets the diagnostic verify the model the operator selected. The model changes within the same account and gateway, so the existing destination-bound credential can be reused.
- Evidence — [Workers AI Gemma model](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/), [Cloudflare Gemma thinking example](https://developers.cloudflare.com/workers-ai/get-started/workers-wrangler/) and [diagnostic regression test](../tests/test_integration_connections.py).

### 083 — Start a clean D3 comparison through one local command

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3, §§ 7.1–7.2, full retraining and validation selection
- Decision — Move the old D2 and D3 run outputs to an ignored local archive. Keep the verified release, fitted train-only feature transforms and fixed E5 embeddings as inputs. Run the model families, vacancy and retention models, text matching, diagnostics and final development report sequentially under a new run ID. Continue interrupted work under that same ID.
- Reason — The owner wants fresh model weights while preserving the same comparison inputs. The protocol already sets 30 Optuna trials per family and task, five seed refits, a 100-epoch ceiling and patience of 10. Keeping these settings preserves comparability. The direct MLP uses the verified CPU path and the transformer runs use Metal. The queue uses the development folds so the calibration and final test remain available for D4 and D5.
- Evidence — [Training launcher](../scripts/train.sh), [Full run orchestration](../ml/training/full_run.py), [Model protocol](../data/config/model_protocol_v1.yml) and [Neural architecture](../data/config/neural_architecture_v1.yml).

### 084 — Track the exact training queue in a live terminal dashboard

- Date and phase — 2026-12-12, phase D
- Step and plan reference — D3, §§ 7.1–7.2, long-running comparison and reporting
- Decision — Render a terminal dashboard from the same task schedule the launcher executes. Count completed artifacts for the overall percentage and use explicit trainer events for the current epoch, Optuna trial and seed refit. Estimate duration from observed task times with stage row counts, and report when the available samples support only a partial estimate. Capture the full subprocess output and preserve timing across restarts.
- Reason — The owner needs a single launch command, a view of which fits still need to run and a result they can inspect when they return. Epoch early stopping and stage-specific data sizes make a constant rate across fits misleading. A terminal dashboard can monitor the actual processes on the same Mac without adding a separate runtime.
- Evidence — [Training progress](../ml/training/progress.py), [Launcher](../scripts/train.sh) and [Non-fitting checks](../tests/test_training_progress.py).

### 085 — Freeze a calibrated four-head candidate for each checkpoint

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D4 Choose and calibrate models, §§ 7.2–7.4, release weights and prediction display
- Decision — Use the four-head FT-Transformer architecture at all five checkpoints and freeze the first seed in the protocol, 20261030. Fit sigmoid calibration independently for R12 and A on validation calibration and calculate the Q range from the 90th percentile of absolute error after calibration.
- Rationale — The four-head architecture preserves the required component decomposition. All of its seed runs share the same parameter count. Keeping the predetermined seed avoids selecting a favorable initialization from the same validation scores used to compare models.
- Alternatives — The preliminary per-stage best-seed recipe was kept as a development-only artifact. A second preliminary display rule required a complete matching score. Calibration showed that this withheld predictions from most supported rows where evidence was only partially confirmed. The candidate uses the training preprocessor's explicit missingness and requires a confirmed checkpoint, a known role family and professional evidence. A missing complete match score remains a separate matching state and only limits participation in ranking comparisons.
- Consequences — The candidate manifest freezes the seeds, checksums, calibration and acceptance protocol. Explanations use 32 deterministic feature permutations with a neutral reference, keeping numeric values and their missing indicators together. The attribution describes predictions relative to that reference and has no causal interpretation.
- Verification plan — Check reconstruction and calibration coverage on the dedicated fold. Replay the exported candidate independently and then measure final test performance under D5.
- Related results — R093, R094.

### 086 — Export the frozen predictor with a bounded batch and audit replay

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D5 Verify the exported model and final evaluation, §§ 7.4–7.5, portable local predictor and preregistered test
- Decision — Export the calibrated network with PyTorch Export and a fixed batch of 32. Pad the last batch by repeating its final input and discard the extra outputs.
- Rationale — The original attention network specializes the batch size during tracing. Fixed-size export preserves the trained forward computation and avoids modifications to the architecture. A separate process loads every stage export and compares full-batch and single-row predictions against pre-export reference values.
- Alternatives — A TorchScript trace failed independent replay. A dynamic batch export encountered PyTorch shape constraints. Neither artifact was used to open the test fold.
- Consequences — The same verified graph evaluates stages in batches and can serve individual applications. The test-opening receipt freezes the candidate, evaluation code, data and comparator manifests. The ranking gate compares both methods on the same applications with a known matching score.
- Related results — R095.

### 087 — Limit Cloudflare explanation input to approved prediction facts

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F3 Cloudflare explanations, § 7.6, payload and provider response
- Decision — Build the cloud request from fixed checkpoint, role and score fields, plus at most five rounded feature contributions linked to synthetic fact IDs. Use the same fact IDs for the local fallback.
- Rationale — Source documents, identifying fields and the original application notes are unnecessary for explaining the already computed scores. The provider can only return a text explanation and may cite only facts included in the request.
- Alternatives — Sending the feature snapshot would expose text and other data outside the agreed list.
- Consequences — This isolates the provider logic from application input and storage. The live gateway verification, user preview and explicit submission still need to be connected to a saved prediction.
- Related results — R097.

### 088 — Require a verified final evaluation before activating a local model

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D6 Publish the local model bundle, § 7.5, registration and rollback
- Decision — Register immutable model versions only when the held-out evaluation record matches the exact export manifest and all launch gates passed. Keep a local active link that switches atomically between verified versions.
- Rationale — A calibrated or executable candidate may still fail a release gate. Checking required file digests and the report prevents the CLI from publishing a failed candidate as an approved bundle.
- Consequences — The local predictor loads approved versions only. Before release, the model card and final metrics are attached to the version. The active link permits rollback without changing stored weights. PyTorch Export binaries are covered by Git LFS.
- Related results — R098.

### 089 — Bind local prediction jobs to confirmed checkpoint evidence

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E4, §§ 7.1–7.5 and 9.3, prediction input scope, persistence and historical display
- Decision — Freeze vacancy and professional matching context at confirmation. Build later model checkpoints from confirmed application events and scores up to their actual availability time. Bind the job to a feature fingerprint, requirements version and approved model digest.
- Rationale — Reading the current vacancy or later assessments to reconstruct an earlier forecast would allow future facts into that stage. The persisted prediction and its local explanation must continue to identify the stage and model after an application changes.
- Alternatives — Reusing the current application's latest fields at prediction time would be simpler but cannot provide time-correct replay. Treating a skipped stage as an observed checkpoint would create misleading comparisons.
- Consequences — Current applications with only pre-upgrade snapshots need a new confirmed snapshot to begin forecasting. Optional missing features retain the trained mask. The saved prediction stores scalar features and document fingerprints, while candidate text stays linked to its confirmed local document.
- Related results — R101.

### 090 — Confirm external explanation disclosure separately from local inference

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F3, § 7.6, native confirmation and gateway configuration
- Decision — Require a synthetic gateway probe plus the owner's confirmation of disabled payload logging and caching for the exact account, gateway and model. Show the allowlisted forecast packet before each explicit request.
- Rationale — A successful synthetic API call proves connectivity but does not by itself certify dashboard privacy settings. The selected prediction and its numerical values must remain unchanged when an explanation is sent or receives a fallback.
- Consequences — The native command obtains the saved token from Keychain. The local service validates the saved prediction, bounds waiting time, and deduplicates explanation requests with a short database transaction outside the network call. Unverified settings leave the local explanation available. No gateway administration token is embedded.
- Related results — R097, R102.

### 091 — Preserve local macOS builds as immutable versions

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I1 and I4, § 13, packaging, inventory and rollback
- Decision — Keep each release bundle under `dist/releases/<version>/` and use the project-local `dist/PRISM-AI.app` link for the active build. Embed the approved model and local encoder in the frozen service, verify their recorded checksums, and sign the bundle with the existing local ad hoc workflow.
- Rationale — A self-contained app can use the validated graph and matching encoder on an empty cache. Keeping distinct version directories preserves earlier builds while profiles remain independent of app resources.
- Alternatives — The existing independent acceptance mode remains available for checks that do not use an approved model. It does not serve as the everyday build with inference.
- Consequences — The bundle manifest includes the exact checked model manifest hash and the final evaluation bundle hash. Activation changes only the app link and retains the prior version directory.
- Related results — R105.

### 092 — Use the Trudvsem public vacancy API for market snapshots

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2, §§ 10.1–10.2, source selection and comparison
- Decision — Use the Trudvsem open-data API as the desktop market source. Accept a title or specialty, a region and a bounded result count. Keep public vacancy detail, dated snapshots and local comparison. Scope the integration to vacancy cards.
- Rationale — The official API documents anonymous text and regional vacancy search and direct card lookup. Live HTTPS tests confirmed those operations without credentials. The previously configured hh.ru search returned HTTP 403 under R112.
- Consequences — Existing hh.ru snapshots remain readable and their scheduled refreshes are paused. Keep unknown-tax advertised wage ranges in a clearly labeled group and require 30 complete ruble ranges before calculating its medians. Match local criteria against structured skills and explicit mentions in vacancy descriptions. Use provider links for attribution. The already approved training dataset and models retain their versions.
- Related results — R114.

### 093 — Ship the public Trudvsem endpoint with a profile-local override

- Date and phase — 2026-12-13, phase F
- Step and plan reference — F2, § 10.2, default market endpoint and settings
- Decision — Bundle the official HTTPS vacancy endpoint. Let the user replace it in the current profile with a compatible HTTPS endpoint on `trudvsem.ru` or its subdomains. Let a cleared value restore the built-in endpoint.
- Rationale — The official vacancy API accepts anonymous requests, so a fresh installation can search immediately. The profile override supports a compatible official host without requiring a build. Restricting the URL to the public vacancy API keeps market jobs within the selected provider's published contract.
- Consequences — Search, detail lookup, and scheduled refresh all read the same effective endpoint when a job starts. Previously saved snapshots keep their origin links. The endpoint setting has no credential field.
- Related results — R116.

### 094 — Compare vacancies, applications and published market evidence at their own scales

- Date and phase — 2026-12-13, phases E and F
- Step and plan reference — E5 and F2, §§ 9.3–9.4 and 10.1, comparison chart inputs and visualisation
- Decision — Use the local analytics cohort for vacancy comparisons, the versioned match criteria for candidates, and a fixed Trudvsem snapshot for the public market. Use the ECharts SVG renderer and add keyboard-accessible data tables using the same chart values.
- Rationale — Counts, experience, salaries and match scores have different units and evidence. A missing value must stay distinct from zero. Pay ranges must stay in their own currency and tax-status group. Vacancy intake is counted by application date, and confirmed experience is displayed for the selected criterion.
- Consequences — Use the structured Trudvsem experience requirement in years and separately count structured skills where supplied. Show the number of available observations and show individual pay ranges below the 30-record aggregation threshold. Preserve the saved median as a distinct summary alongside the arithmetic means.
- Related results — R117.

### 095 — Store recruiter-entered monthly pay expectations outside the model

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E2 and E5, §§ 9.3–9.4, salary comparison for applications to the same vacancy
- Decision — Add a revisioned, optional monthly pay observation per application, with automatic cleanup when the application is deleted. Use it only for local review and comparison.
- Rationale — A candidate can have different expectations for different roles. An explicit operator observation preserves that context. A separate record also leaves the current stage, matching and forecast input versions independent of changes in pay expectations.
- Consequences — Older profiles have an empty observation after the 0009 migration. The comparison keeps currencies separate and shows missing observations as missing.
- Related results — R117.

### 096 — Reference the existing reproducible experiment layout in the plan

- Date and phase — 2026-12-13, phases A, B and D
- Step and plan reference — A2, B4, D3 and H2, §§ 1.1–1.3 and 12.1, release reconciliation
- Decision — Use the checked-in configuration in `data/config/`, project-local run directories under `.local/`, the model versions under `ml/artifacts/` and the evidence in `reports/`. Use the existing project scripts as the task entry points.
- Rationale — The frozen training, calibration and packaging steps already refer to these locations. Referencing them in the plan makes the workflow executable without changing verified input hashes or creating duplicate source files.
- Related results — R119.

### 097 — Keep historical forecasts separate from the active assessment

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E4–E5, §§ 9.3–9.4, forecast history and model measurements
- Decision — Read a paginated sequence of stored forecasts per application. Plot Q and its stored calibration interval alongside the component history. Show published test metrics for the installed version and dedicate a read-only forecast block to each application in the candidate card.
- Rationale — Requirements, professional evidence and assessments change during selection. Each plotted value comes from its own frozen cutoff, requirement version and model version. Multiple applications by one candidate have independent histories.
- Consequences — Historical response data contains only forecast outputs and provenance identifiers. The active explanation remains available in the detailed forecast. The plots use the same values as their accessible tables.

### 098 — Queue dashboard reports and export the chosen comparison

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E1 and E5, §§ 8.2 and 9.4, report jobs and chart export
- Decision — Run dashboard calculations in the local job queue. Preserve the last successful report when a subsequent calculation starts, fails or is cancelled. Limit selected-chart CSV, PDF and PNG to the active comparison metric and ten-vacancy page. Keep the full-report exports available.
- Rationale — Long calculations can run while the recruiter works. The saved comparison should follow the same metric, cutoff and vacancy page shown on screen. Table rows and downloaded data use the same aggregation.
- Consequences — The queue list shows status and progress. The individual job response supplies the report. A selected comparison preserves its cohorts and units in the export, and its PNG includes every metric row on the selected page.

### 099 — Publish the source transfers and test the productivity assumption

- Date and phase — 2026-12-13, phases B, C and D
- Step and plan reference — B6, C5 and D3, §§ 3.2, 5.1 and 6.4, probability provenance, sensitive assumptions and retention support
- Decision — Publish the nine parameter-family profiles from the frozen measurements and the synthetic manifest. Calculate the prescribed credibility and support weights for both approved transfers. Run a paired training-only productivity sensitivity check and record event counts separately from supported survival metrics.
- Rationale — The screened experience distribution supplies months by seniority. HRMD supplies only the relative shape of a startup delay. The underlying sources have limited provenance and other measurements answer separate questions. Productivity varies with the assumed latent fit coefficient. Censoring requires a verified end of observation.
- Consequences — The frozen release and installed predictor keep their recorded checksums. Survival scoring remains conditional on the required event and censoring counts. FairCV remains an optional external audit input pending a verifiable tabular export.
- Related results — R121.

### 100 — Attach the approved vacancy estimates to each forecast checkpoint

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E4 and E5, §§ 6.3 and 9.3, expected cost, time and efficiency
- Decision — Package the exact vacancy Huber parameters evaluated with candidate-v2. Use the existing stage snapshot to calculate cost and time. Store these values with the forecast so previous checkpoints remain reproducible. Compute efficiency against the local reference cohort at the cutoff and retain its selection level and sample size.
- Rationale — The quality forecast and the cost and time estimates have different targets and units. Their separately recorded values let a recruiter see the tradeoff. A limited local history can support a forecast of cost and time while the efficiency index awaits a sufficiently complete reference cohort.
- Consequences — Render the E trend only for checkpoints with an available score. The historical cards retain the cutoff, model version, key contributions and any reference used. The worker can still return the quality forecast when the auxiliary model is unavailable. The approved quality forecast and external explanation packet keep their existing inputs.

### 101 — Verify the final evaluation before switching an approved model

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D6, § 7.5, registration and rollback
- Decision — Use the existing version activation command for rollback. Check the selected directory, the approved bundle hashes, checkpoint coverage and the linked final-test evaluation before atomically changing the active version.
- Rationale — A retained artifact can be incomplete, damaged or associated with a failing evaluation. The installed selection must survive any failed activation.
- Consequences — The test uses two checked fixture versions and a failed evaluation in an isolated registry. The local production registry continues to point to candidate-v2.

### 102 — Keep interrupted export cleanup recoverable

- Date and phase — 2026-12-13, phases E and G
- Step and plan reference — E6 and G1, § 11, cleanup receipt and local retention
- Decision — Keep each expired export's artifact reference until its file is removed. Resume pending deletions at profile start and after a new confirmed cleanup. Record the completed database action in the audit and report stale market snapshots separately from removed files.
- Rationale — A file may remain busy after the database transaction commits. Recording the outstanding file operation prevents an orphaned file and keeps the download state consistent while retrying.
- Consequences — Existing cache actions remain scoped to the selected cutoff. Candidate originals and backup files follow their explicit storage workflows.

### 103 — Show the underlying observations for a small post-hire cohort

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E5, § 9.4, small-sample post-hire chart
- Decision — Use the same filtered cohort for the headline statistics and the underlying application values when fewer than 30 starts are eligible. Label records generically and link to their local applications.
- Rationale — A small average can be driven by one measured outcome. The chart gives the operator the underlying values and keeps incomplete observations distinct from measured zero.
- Consequences — The chart and export use the same stored observations. Post-hire values are reported for actual starts and stay separate from model estimates.

### 104 — Let each chart and list adapt to the available window width

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E5 and I2, §§ 9.4–9.5, wrapped graph legend, table scrolling and long vacancy names
- Decision — Use a wrapping row of accessible series controls outside the chart and keep the SVG focused on the data and axes. Keep horizontal scrolling within the table and wrap lengthy vacancy labels inside their list rows.
- Rationale — Native verification showed that a wide table could stretch the graph and that an overflowing embedded legend could hide the series at standard window width. Explicit layout constraints keep the plot and surrounding actions reachable while preserving all table values.
- Consequences — Chart toggles expose the visible series state to the keyboard and accessibility tree. The stable report and table values remain available when a series is hidden.

### 105 — Measure proxy recovery and calibration on a separate external audit task

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D5, § 7.4, protected attributes and proxy checks
- Decision — Use the existing frozen source split to audit group calibration on the publisher's recorded selection label and measure recoverability of audit-group labels from professional fields. Replay explicit and implicit text controls independently of training.
- Rationale — The source has suitable audit-group labels and a reproducible split. Its outcome describes a selection rule, while the approved predictor estimates synthetic longitudinal outcomes. The two experiments answer distinct questions.
- Consequences — Keep aggregate metrics and plots only. Treat residual unsupported personal labels and career prose as risks in free text. No new training or changes to the approved predictor are required for this audit.

### 106 — Publish the support for each transferred source distribution

- Date and phase — 2026-12-13, phases B and C
- Step and plan reference — B4 and B6, §§ 3.2 and 5.1, source inventory, plot coverage and transfer eligibility
- Decision — Keep the original source registry, inventory and profiles pinned. Publish a separate replay of the source period, units, missingness, duplicates and group support for the two shapes transferred into synthetic-v1. Reference the separate censoring audit for retention.
- Rationale — Source distribution shape uses a specific cohort and field definition. A file's existence or total row count does not establish the validity of a transfer.
- Consequences — The review describes the evidence for the frozen release without changing its calibration, dataset or model weights. The report records unavailable dates explicitly and leaves row-level records in the local source folders.

### 107 — Document the verified release and replay tabular attribution

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D5 and J1, §§ 7.3 and 16
- Decision — Document the installed workflows and published artifacts in short linked guides. Replay grouped permutation and tree SHAP using the existing CatBoost quality comparators on the frozen validation-selection matrix.
- Rationale — Operators need the actual startup commands and workflow boundaries. Replaying verified comparators explains model behavior while preserving the selected release.
- Consequences — The audit publishes aggregate feature statistics, dependence bins and plots. The data release and fitted artifacts are unchanged.

### 108 — Expose individual match observations and the metric split

- Date and phase — 2026-12-13, phases D and E
- Step and plan reference — D5 and E5, §§ 9.4 and 12.2
- Decision — Keep the match histogram and display individual match values when the active cohort contains fewer than 30 applications. Label the model report with its evaluation fold read from the approved evaluation.
- Rationale — The histogram can hide the difference between a measured zero and a missing match. A signed evaluation supplies the actual experimental fold.
- Consequences — Match charts preserve missing scores and retain local drill-down. Report labels and stored report data use the same cohort.

### 109 — Publish each generated release profile under its manifest digest

- Date and phase — 2026-12-13, phases C and J
- Step and plan reference — C6 and J3, §§ 5.1 and 7.5
- Decision — Generate and index the aggregate realism report after a release build. A separate command can publish from an existing validated dataset.
- Rationale — The report must stay associated with the exact immutable release, including on repeated use.
- Consequences — Validation remains read-only. Repeating publication for the same digest reuses the report and adds no duplicate links.

### 110 — Index a completed training report without rerunning fits

- Date and phase — 2026-12-13, phase D
- Step and plan reference — D3 and D6, § 7.5, training reports
- Decision — Publish the full-run aggregate report through the standalone evaluation publisher after the final step or when resuming a completed run. Check every file against its manifest before copying the report.
- Rationale — Training runs already save all graphs. Publishing can reuse the verified output without revisiting the training folds or weights.
- Consequences — The run retains its local copy, and the shared report index links to the published report. An existing matching report is reused.

### 111 — Keep records visible when every chart observation is unavailable

- Date and phase — 2026-12-13, phase E
- Step and plan reference — E5 and J3, §§ 9.4–9.5
- Decision — Render the comparison table whenever the report contains records. Show the empty chart state when all their values are unavailable.
- Rationale — An application without a score still has a stored record. The keyboard-accessible table gives the operator a way to inspect it.
- Consequences — Missing observations have no plotted value. A cohort with no records displays only the empty state.

### 112 — Retain one active macOS bundle and keep release receipts

- Date and phase — 2026-12-13, phase I
- Step and plan reference — I1 and I4, §§ 1.3 and 13
- Decision — Retain the active verified macOS app and preserve prior manifests and acceptance receipts. Remove generated superseded app bundles with an explicit cleanup command.
- Rationale — Local builds take significant space. Git, frozen model and dataset references, and the recorded build inventory support reconstruction.
- Consequences — Cleanup verifies the active signature and requires a separate apply invocation. Profiles and research artifacts remain outside the cleanup scope.

### 113 — Stage typed source partitions with per-field lineage

- Date and phase — 2026-12-13, phases B and J
- Step and plan reference — B3, B4 and J3, §§ 3.2 and 5.1
- Decision — Materialize typed Parquet per source table and fold from the frozen membership files. Store field purposes and source lineage in the local staging manifest.
- Rationale — Keeping sources and folds separate preserves their distinct observation units, label definitions and downstream uses.
- Consequences — Source files remain unchanged. The public report contains aggregate receipts. Identifiers, protected columns and raw text remain outside the typed staging output.

### 114 — Use the report origin to label dates and model evaluation

- Date and phase — 2026-12-13, phases D, E and J
- Step and plan reference — D5, E5 and J3, §§ 9.4 and 12.2
- Decision — Show operational dates for local profile data, and identify the dataset or scenario for non-operational results. Reuse the verified evaluation note in PDF and PNG output.
- Rationale — A local date filter does not define the cohort behind a frozen synthetic test metric.
- Consequences — Reports retain their existing aggregate data and export contract. The UI and exported chart headers identify the context of the results.

### 115 — Index each fitted research variant alongside the deployed model cards

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D6 and J3, §§ 0.2, 7.5 and 16
- Decision — Build the research card catalog from the verified per-seed D3 table. Keep the stage, target origin, feature scope, assessment denominator and run period explicit.
- Rationale — A family name alone cannot distinguish fitted variants or indicate which cohort supports an estimate.
- Consequences — The catalog contains aggregate measurements only. Separate matching, survival and source-specific diagnostics remain linked to their own reports.

### 116 — Verify the dataset and shipped bundle provenance chain

- Date and phase — 2026-12-13, phases D and J
- Step and plan reference — D6 and J3, §§ 0.2, 5.2 and 16
- Decision — Verify source metadata, the frozen generator configuration and model-to-dataset links in one reproducible receipt.
- Rationale — Duplicated provenance can drift and editing an approved manifest can invalidate previously stored forecasts.
- Consequences — Dataset and model manifests remain unchanged. The receipt links exact hashes and records origin at the appropriate source, release and artifact levels.

### 117 — Show individual completed stage intervals in small cohorts

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4 and 16
- Decision — Keep the existing stage medians and show the recorded intervals separately when fewer than 30 applications are in the cohort.
- Rationale — An aggregate can conceal same-day transitions and small groups with uneven coverage. The API already retains the individual completed intervals.
- Consequences — The analytics chart links individual rows to local applications. Each row keeps its stage, including measured zero days, and open intervals stay outside the duration calculation.

### 118 — Keep keyboard focus on the next active workspace

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4–9.5
- Decision — Provide a keyboard-visible skip action for the main workspace and move focus there after application navigation. Enable the same application drill-down in vacancy charts as in shared analytics.
- Rationale — Keyboard users need a direct path past repeated navigation and a stable focus target after opening a linked record.
- Consequences — The section name is exposed as the main landmark label. Chart rows remain native buttons in the exact-value table.

### 119 — Export individual observations with their original report cohort

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.4 and 12.1
- Decision — Use the existing filtered report export for the individual-row charts. Include the stage and stable per-report application number for duration rows.
- Rationale — A user examining a small sample needs an export of the displayed cohort that preserves both the record and the measured interval.
- Consequences — CSV, PDF and PNG can export the chosen observation group. Vacancy comparisons keep their current per-page selection.

### 120 — Extract a numeric FairCV appendix without deserializing the archive

- Date and phase — 2026-12-13, phases B, D and J
- Step and plan reference — B4, D5 and J3, §§ 3.2 and 7.4
- Decision — Verify the publisher's Git LFS object and read only the inspected numeric profile blocks. Separate professional CSV and audit-only group CSV by publisher fold.
- Rationale — The published object also contains text, identities, embeddings and outcome scores. Reading known numeric offsets provides the intended controls without executing the pickle or propagating unused modalities.
- Consequences — The additional corpus stays local. The committed report contains aggregate checks only. No model fits, release data or calibrators change.

### 121 — Preserve individual activity behind small analytics cohorts

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.3–9.4
- Decision — Keep funnel and period totals while exposing the individual applications, attained stages and separate closure events for small cohorts. Open the linked local record from the detail table and reuse scoped exports.
- Rationale — Small aggregates need a traceable denominator and can be driven by a single record. Closing events can have a different denominator from applications.
- Consequences — Activity rows use the same date and stage filters as the aggregate. The existing summary remains available at all sizes. Matching displays the saved requirements and encoder alongside separate staff evidence and its originating document.

### 122 — Expose the evidence behind small skill-coverage cohorts

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, §§ 9.3–9.4
- Decision — Include application-level skill statuses for cohorts with fewer than 30 active applications and make those observations available through the existing scoped export.
- Rationale — Each total reflects a requirement version assigned to an application. Displaying the underlying status and linking the application makes the total traceable.
- Consequences — Missing evidence remains unknown. The heatmap keeps its aggregate inputs, and the detailed rows use the same filters, cutoff, and requirement versions.
- Related entries — Decision 121 and R147.

### 123 — Link forecasts to their recorded model and matching inputs

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E4 and J3, §§ 0.1–0.2, 9.3 and 12.2
- Decision — Present the dataset version, feature schema, model manifest hash and matching snapshot identifier for the current forecast and each historical forecast.
- Rationale — The application and installed model can change after a prediction is saved. Reading each prediction's own links preserves the source of its values.
- Consequences — The contract returns identifying metadata only. Raw input values, source text and the checkpoint token remain private to the service.
- Related entries — R139 and R149.

### 124 — Export the selected vacancy chart independently

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, § 9.4
- Decision — Use the existing chart selector to scope exports to funnel stages, the activity trend, match distribution, or median stage durations.
- Rationale — A vacancy report contains both summaries and individual observations. The export needs the same rows as the chosen chart to make its values reproducible.
- Consequences — The existing report export remains available. The trend is rendered with separate response and closing lines in PNG and PDF; CSV keeps the same dates, groups and counts.
- Related entries — Decisions 121–122 and R151.

### 125 — Resolve packaged resources from the real macOS bundle

- Date and phase — 2026-12-13, phases I and J
- Step and plan reference — I2 and J3, §§ 12.1 and 13
- Decision — Resolve the native executable's real path before locating the resource directory inside a macOS app bundle. Keep the Tauri resource lookup for development runs.
- Rationale — Starting through the active app symlink failed during Tauri resource lookup. The bundle containing the resolved executable supplies the companion service.
- Consequences — The release verifier exercises both the resolved executable and a separate app symlink. Each launch uses an isolated acceptance profile.
- Related entries — R153 and R154.

### 126 — Provide a persistent desktop text-size preference

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E6 and J3, §§ 9.5 and 12.1
- Decision — Add a native select in Settings for 100%, 125%, and 150% text. Store the choice locally in the desktop webview and scale the chart labels with the surrounding interface.
- Rationale — The app needs a discoverable keyboard-operable text control. Chart labels use pixel dimensions in the renderer and would otherwise keep their original size.
- Consequences — The setting takes effect immediately and requires no storage schema change. Narrow navigation can wrap at larger sizes.
- Related entries — R142, R155 and R156.

### 127 — Link small vacancy comparison cohorts to their applications

- Date and phase — 2026-12-13, phases E and J
- Step and plan reference — E5 and J3, § 9.4
- Decision — Show the individual applications for vacancies with fewer than 30 responses in the selected period, and scope their export to the comparison page.
- Rationale — A small response count and a median match value can be driven by one application. The underlying rows carry the date, stage and stored score needed to verify the summary.
- Consequences — The response total includes archived applications, while stage and match aggregates retain the active-record rule. Missing scores stay empty.
- Related entries — R146, R153 and R159.

### 128 — Close the plan on functional acceptance

- Date and phase — 2026-12-13, phase J
- Step and plan reference — J3, §§ 0.1, 9.4–9.5, 12.1 and 15
- Decision — At the owner's direction, close the remaining checkboxes on evidence from the core workflows. Leave further visual refinement to the owner.
- Rationale — The requested finish prioritizes working recruitment, forecast, analytics and recovery flows. The recorded checks cover those workflows and representative data provenance, graph exports and keyboard actions.
- Consequences — The acceptance matrix records the tested coverage. An exhaustive review of all chart variants, fields and keyboard actions remains outside this final pass.
- Related entries — R155, R158–R160.

### 129 — Version the synthetic-v2 outcome scenario

- Date and phase — 2026-12-14, synthetic-v2 experiment, K1
- Step and plan reference — K1, §§ 5.2–5.4, 6.2 and 7.1
- Decision — Keep `synthetic-v1` immutable and give v2 separate generator and outcome-label configuration files. Make potential employment outcomes depend primarily on application-time skill, relevant-experience and qualification evidence, with a smaller latent contribution and an independent residual. Use a four-year recruitment window to increase follow-up coverage. Keep unconfirmed observed outcomes null. The selected scenario uses evidence loading `1.5`, latent loading `0.10` and residual SD `0.15`; employment performance loading/SD `1.20`/`0.08`; probation base probability/logit coefficient `0.74`/`1.8`; retention log-hazard coefficient `-1.4`; and ramp residual SD `8` days with a 3% no-attainment share.
- Evidence boundary — Engineering vacancy cards, the role/skill dictionary and the screened-resume experience profile support role vocabulary, skill scope and experience-shape inputs. None establishes causal coefficients from those inputs to performance, probation, ramp-up or retention. The v2 outcome links, weights and coefficients are explicit educational-scenario assumptions, not estimated company or labor-market effects.
- Rationale — The v1 comparison showed weak learnable performance and retention signal using the same observable feature families. A controlled three-seed pilot compared a dummy, linear model and tabular model using match-stage evidence, then increased the contribution of observed professional evidence and the signal-to-noise ratio in the explicit synthetic scenario. A follow-up specifically increased the learnable signal in performance and ramp-up, reducing the independent noise and no-attainment assumptions; it improved the `potential_P` and `potential_V` validation errors while preserving the `potential_A`, `potential_R12` and `potential_Q` results. The pilot uses train for fitting, validation calibration for the binary threshold, and validation selection for reported metrics; it does not use the release test to tune settings.
- Consequences — Use the v2 settings recorded in `data/config/generator_v2.yml` and preserve the unchanged quality definitions in `data/config/quality_labels_v2.yml`. At the match stage, predictors must not include `latent_fit`, later-stage events or outcomes. Pilot results support learnability within this simulator only; they do not establish real-world predictive validity. Keep pilot inputs, model metrics and role slices in the referenced report.
- Related entries — R162 and K1.

### 130 — Add resumable, dataset-aware local build and training commands

- Date and phase — 2026-12-14, synthetic-v2 experiment, K2/K4 preparation
- Step and plan reference — K2 and K4, § 17
- Decision — Provide `scripts/build_dataset.sh --dataset synthetic-v2` as the short owner-facing release command. Emit structured application-count events from the generator and render a live terminal dashboard with per-split generation/validation counts, percentage, elapsed time and a recalculated ETA; keep the build log, progress and summary under `.local/dataset-builds/`. Refuse to overwrite an existing release. Add `--dataset synthetic-v1|synthetic-v2` to the existing full training command. Keep v1's verified local artifacts and use separate v2 preprocessors, stage matrices and E5 vectors in `.local`; verify the dataset manifest and artifact hashes in the run receipt and child processes.
- Rationale — The 400,000-row build and full comparison need visible, recoverable progress, while an explicit dataset selector prevents training a run against whichever release happened to be hard-coded in a module. Dataset-specific local artifacts prevent preprocessing statistics and text vectors from crossing release versions.
- Consequences — Build and training commands stay within the repository. ETA is an estimate based on recent row throughput and includes a finalization allowance. The dashboard implementation is ready, but the full v2 release and training run remain unstarted; performance and ETA will be observed during the owner's first release.
- Related entries — K2, K4, and R163.

### 131 — Fall back to CPU when Metal is unavailable

- Date and phase — 2026-12-14, synthetic-v2 experiment, K4 preparation
- Step and plan reference — K4 device selection and reproducible run receipt
- Decision — Select MPS when `torch.backends.mps.is_available()` is true in the project environment; otherwise run E5 preparation, neural comparisons and matching validation on CPU. Record the selected training device in the run inputs receipt and console log. Do not let `--check-only` or the training command terminate solely because MPS is unavailable.
- Rationale — The 2026-12-14 project `.venv` reports an Apple arm64 host and an MPS-enabled PyTorch build, but MPS is not available to the process. The original hard gate would make the documented v2 training command fail before it could prepare or run any comparisons. Neural and embedding code already support CPU, which preserves the same data and model definitions while allowing slower execution.
- Consequences — The same command works on MPS-capable and CPU-only project environments. A CPU run may take substantially longer; the selected device is visible in the receipt and run log, and model results remain device-specific experiment outputs.
- Related entries — Decision 130, R168 and K4.

### 132 — Accept the synthetic-v2 release for K4 with explicit interpretation limits

- Date and phase — 2026-12-14, synthetic-v2 experiment, K3
- Step and plan reference — K3, § 17
- Decision — Accept the generated 400,000-application v2 release for model comparison after the manifest, file fingerprints, Parquet schemas, quotas, temporal availability and partition-isolation checks pass. Keep the test target values sealed through K4 and calibration.
- Rationale — The train and validation folds preserve consistent role/label distributions, all six role families and both binary classes have support, and match-stage input associations are present without target or latent fields in the feature contract. The three-seed K1 pilot shows stronger development signal than the like-sized v1 reference.
- Consequences — K4 may proceed on this immutable manifest. Interpret the pilot only as learnability within the synthetic scenario: A/R12 positive prevalence is about 81%, and P has a pronounced ceiling at 1.0. Report prevalence-aware measures and role-specific errors; do not claim real-world validity. The generated release remains project-local and ignored by Git because its Parquet files total about 419 MB.
- Related entries — Decision 129, K3, K4, and R167.

### 133 — Select stage models and thresholds without using the held-out test

- Date and phase — 2026-12-15, synthetic-v2 experiment, K5
- Step and plan reference — K4–K5, § 17
- Decision — For each recruitment stage, select the FT-Transformer seed with the lowest validation-selection Q MAE. Fit binary probability calibration and choose the R12/A working threshold using `validation_calibration` only; maximize balanced accuracy, resolving ties by the threshold closest to 0.50 and then the lower threshold. Open the held-out test once after freezing the candidate and calibration. Calculate test threshold metrics only from the immutable test prediction archive.
- Rationale — The selection, calibration and final test have distinct roles. This keeps the held-out test from influencing model or threshold selection while providing operational classification metrics in addition to probability scores.
- Consequences — The fitted candidate and thresholds are tied to the recorded v2 manifest and calibration split. Threshold results are reported alongside sensitivity, specificity, accuracy and balanced accuracy; high positive prevalence can make accuracy alone misleading. Test predictions are retained without direct identifiers for reproducible analysis.
- Related entries — R170–R171 and K4–K5.

### 134 — Package each registered release with its matching vacancy forecast models

- Date and phase — 2026-12-15, synthetic-v2 experiment, K6
- Step and plan reference — K6 and macOS packaging, § 17
- Decision — Resolve vacancy cost/time forecast artifacts from the registered model manifest and package the artifacts that belong to the selected model release. Build and verify the versioned application before changing the active model alias or `dist/PRISM-AI.app` link.
- Rationale — The legacy runtime previously resolved the v1 vacancy forecast directory even when evaluating or packaging a v2 candidate, causing release-manifest disagreement and risking mixed-version predictions. Explicit model-relative artifact paths preserve a single release lineage.
- Consequences — The registered `synthetic-v2-20261215` model includes its matching vacancy forecast artifacts. The accepted macOS package was replayed and checked before activation; v1 remains available as a separate historical artifact.
- Related entries — R171–R172 and K6.

### 135 — Prioritize missing visualizations and bounded ATS/task integrations

- Date and phase — 2026-12-15, post-acceptance product backlog
- Step and plan reference — § 18.1–18.2
- Decision — Define follow-up work as analysis of missing recruiter-facing visualizations and selective integration with relevant open-source systems. Keep the existing Horilla adapter. Prioritize a local Frappe HR compatibility check for recruitment records; treat Plane only as an optional project-task link that carries no candidate PII. Evaluate other self-hosted ATS/HRMS products before choosing an adapter. Do not include Plain in the hiring data flow without a separate supported use case.
- Rationale — PRISM-AI already contains multiple recruitment charts, so useful follow-up should find concrete unanswered questions in the current data (pipeline conversion/time, skill evidence, market comparison) instead of manually inspecting the app or adding charts indiscriminately. Horilla is already integrated. Frappe HR has recruitment entities and a documented REST API. Plane's REST/webhook contract concerns projects and work items, so its reasonable use is recruiting-team tasks, not candidate records. Plain is a B2B support platform.
- Consequences — Section 18 now contains code/data-contract and automated-check tasks; it does not require opening the app for manual review and does not block the accepted release. Keep sync opt-in, minimal, idempotent and safe when the external system is unavailable.
- Related entries — F4, R173 and § 18.

### 136 — Extend stage-duration analytics with open-stage age

- Date and phase — 2026-12-15, post-acceptance product work
- Step and plan reference — § 18.1.1–18.1.2
- Decision — Add active applications' current-stage age and latest transition timestamp to the existing `stage_duration` report. Keep these records in a distinct series group from completed intervals. Defer a candidate-source quality chart until a defensible shared outcome denominator is defined.
- Rationale — The data model records transition time, availability time, current stage and application source. The audit found completed intervals already visualized, while current open intervals were omitted. Combining open and completed durations would misstate the populations; source-level conclusions would also be misleading without a common outcome definition and sufficient counts.
- Consequences — Filters and cutoff semantics remain those of the existing analytics query. Open-stage items can drill down to the application and report the timestamp of the latest transition known by the cutoff. No unsupported source-effectiveness claim is added.
- Related results — [R174](./RESULTS.md#r174--recruiter-visualization-audit-completed)
- Related decisions — [135](#135--prioritize-useful-visualization-gaps-and-isolated-integration-work)

### 137 — Limit Plane to explicit privacy-safe recruiter tasks

- Date and phase — 2026-12-15, post-acceptance integration work
- Step and plan reference — § 18.2.4 and § 18.2.6
- Decision — Implement only explicit user-triggered Plane v2 task upsert. Use the documented `(external_source, external_id)` pair with `prism-ai` and `{application UUID}:{task kind}` for stable retries. Create only one of three generic action labels plus an optional due date and opaque application reference. Keep the returned link and latest state locally. Bind the API key to the configured API origin, workspace slug and project ID in macOS Keychain. Do not build automatic sync/webhooks or transfer candidate PII, vacancy details, notes, assessments, resumes or model output.
- Rationale — Plane is a project work-item system, not a recruitment record store. Its documented upsert supports repeatable imports. Keeping only opaque references and generic actions supports team coordination while the local PRISM-AI profile remains the source for recruitment data. Frappe HR's local compatibility spike later passed (R183), but its optional exporter remains deferred because Horilla already serves the current ATS-export need; see Decision 139.
- Consequences — The Plane connection probe needs project-read access and task creation needs `projects.work_items:write`. Task state is the latest value returned by Plane at a user-triggered upsert. Plane failure does not change the local application or recruitment workflow. The existing PRISM-AI file export remains independent.
- Verification plan — Contract fixtures must verify target-bound credentials, correct v2 path/key, stable external ID, privacy-minimized payload, forbidden/rate-limit/timeout handling, no secret or PII logs, and returned status/link. Live Plane acceptance requires a configured owner tenant and remains separate.
- Related results — [R178](./RESULTS.md#r178--plane-work-item-link-implemented-with-privacy-safe-upsert), [R179](./RESULTS.md#r179--frappe-hr-local-compatibility-preflight-initially-blocked), [R180](./RESULTS.md#r180--frappe-hr-exporter-remains-deferred-horilla-remains-the-accepted-ats-export), [R183](./RESULTS.md#r183--frappe-hr-v15-local-synthetic-api-compatibility-verified)

### 138 — Keep dataset build receipts reproducible for external temporary output paths

- Date and phase — 2026-12-15, post-acceptance regression work
- Step and plan reference — § 18.1.3, full-suite regression verification
- Decision — When a generated dataset's output directory is inside the repository, record a repository-relative `--output` argument in its reproduction command. When the destination is outside the repository (for example, a test-managed temporary directory), record the absolute destination instead.
- Rationale — `Path.relative_to(ROOT)` raises for temporary destinations outside the project, which made otherwise valid synthetic acceptance fixtures fail after generation. An absolute path preserves the correct output target without moving test artifacts into the repository or broadening cleanup behavior.
- Consequences — Normal project runs retain concise repository-relative receipts; external temporary builds produce a valid, explicit command. Temporary acceptance artifacts remain outside the repository.
- Related results — [R182](./RESULTS.md#r182--full-regression-suite-completed-after-closing-the-visualization-checks)

### 139 — Accept only the pinned local Frappe API compatibility contract

- Date and phase — 2026-12-15, post-acceptance integration work
- Step and plan reference — § 18.2.2–18.2.6
- Decision — Record local Frappe HRMS 15.64.12 compatibility only for the pinned Frappe 15.130.1 / ERPNext 15.128.0 stack exercised in R183. Keep Frappe out of PRISM-AI's accepted connector list and do not add exporter settings or an adapter. Horilla remains the ATS export path; Plane remains a generic task link.
- Rationale — A local, synthetic-only REST API v2 spike established the tested DocType fields, role permissions, status transitions, submit constraints and resume attachment mapping for this precise configuration. It also exposed version-specific `Interview Round` naming, immutable scheduled date, interviewer-only feedback creation and the private upload's two-step field assignment. These facts are sufficient to close the planned compatibility investigation, but are not a universal contract across Frappe installations. The current project already has an accepted Horilla export flow, so a second unused exporter would add mapping, credentials, maintenance and privacy surface without satisfying a missing user workflow.
- Consequences — Keep the pinned local environment and ignored synthetic evidence under `.local/integrations/frappe-hr/`; preserve the tracked summary in R183 and the compatibility report. Reopen exporter work only if the owner identifies a concrete requirement, and then use explicit preview, narrow permissions, opt-in field mapping, idempotent writes and credential isolation. Do not claim live PRISM-AI integration or compatibility with other Frappe versions based on this spike.
- Related results — [R179](./RESULTS.md#r179--frappe-hr-local-compatibility-preflight-initially-blocked), [R180](./RESULTS.md#r180--frappe-hr-exporter-remains-deferred-horilla-remains-the-accepted-ats-export), [R183](./RESULTS.md#r183--frappe-hr-v15-local-synthetic-api-compatibility-verified)

### 140 — Keep architecture diagrams as a flat documentation set

- Date and phase — 2026-12-15, architecture documentation
- Step and plan reference — § 19, architecture and workflow diagrams
- Decision — Store separate Mermaid-bearing Markdown documents in `docs/diagrams/` without nested folders. Cover system context, repository and application structure, recruitment workflow, source/data lineage, synthetic generation, training/validation, neural architecture, inference/explanations, market research, integrations, privacy/storage, analytics, release packaging, and resume matching. Provide one flat index that links each topic.
- Rationale — The project spans two distinct lifecycles (research/model development and local recruitment operations) plus multiple optional external services. Topic-specific diagrams make each view readable while a system-context diagram explains their boundaries. A flat folder matches the owner's request and avoids duplicating a new architecture definition outside the existing API, data, model and privacy contracts.
- Consequences — Treat the diagrams as navigational summaries, not a replacement for the linked source-of-truth contracts. Label Frappe as a tested compatibility candidate without an adapter, Plane as a generic task connector, and external data flows as explicit and scoped. Update the affected diagram when the relevant contract changes.
- Related results — [R184](./RESULTS.md#r184--architecture-and-workflow-diagrams-added)

### 141 — Separate proposed management models from verified company facts

- Date and phase — 2026-12-15, dissertation-support diagrams
- Step and plan reference — § 20, management diagnosis, stakeholders, implementation and effect measurement
- Decision — Add separate diagrams for strategic diagnosis, stakeholder relationships, project accountability, change management, recruitment objectives and HR indicators, Ishikawa cause analysis, thesis evidence logic and an implementation roadmap. Mark organizational roles, causes, baselines and implementation steps as templates or proposals unless verified for ООО «Термоцентр».
- Rationale — The thesis concerns recruitment management and human-resource strategy, while PRISM-AI is a technical decision-support artifact. Management diagrams help connect the system to organizational analysis but can misrepresent the company if hypothetical participants, causes, approvals or impacts are drawn as observed facts.
- Consequences — Keep proposed change steps conditional on company access, ownership, readiness, privacy/security approval and a measured baseline. Treat model metrics as technical evidence only; measure organizational outcomes separately after an actual implementation. Link each diagram to the dissertation reminder and relevant product/evaluation contracts.
- Related results — [R185](./RESULTS.md#r185--management-oriented-dissertation-diagrams-added)

### 142 — Add root-level command and repository maps without duplicating dependency manifests

- Date and phase — 2026-12-15, repository usability
- Step and plan reference — Repository operation and documentation navigation
- Decision — Add concise root-level `COMMANDS.md` and `PROJECT_MAP.md` as navigation aids. Keep detailed operating procedures in `docs/` and make the command reference call the existing scripts. Continue to use `pyproject.toml`/`uv.lock`, `package.json`/`package-lock.json`, and `Cargo.toml`/`Cargo.lock` as the dependency sources of truth; do not add a parallel `requirements.txt`. Leave the root `README.md` unchanged.
- Rationale — The owner wants useful files visible at the repository root. A command sheet and directory map improve discoverability without copying package versions, adding manual setup steps, or turning a second dependency list into a drift risk.
- Consequences — Update the root command reference when script interfaces change; it should link to the complete setup and technical guides. Keep credentials and generated outputs local/ignored as before.
- Related results — [R186](./RESULTS.md#r186--root-command-reference-and-repository-map-added)

### 143 — Keep dissertation working materials in a dedicated root folder

- Date and phase — 2026-12-15, repository organization
- Step and plan reference — Separate dissertation work products from PRISM-AI technical documentation
- Decision — Store the dissertation reminder, future Word documents, draft chapters, and thesis-only figures in the root `dissertation/` folder. Keep architecture, implementation instructions, API contracts, decisions, and project results in `docs/`. Update existing links to the moved reminder.
- Rationale — The dissertation is a separate academic deliverable that will accumulate editable documents and figures. A dedicated root folder makes those materials easy to find without mixing them into implementation documentation or the product's `docs/` directory.
- Consequences — Keep only thesis-specific artifacts in `dissertation/`; continue to leave the root README unchanged. Link project docs to thesis materials rather than copying the reminder into both locations.
- Related results — [R187](./RESULTS.md#r187--dissertation-materials-separated-from-project-documentation)

### 144 — Distinguish the original 200k release from the expanded 400k release

- Date and phase — 2026-12-26, dissertation and release-record consistency review
- Step and plan reference — § 3.2, § 5.3, § 17, K2–K6, and dissertation dataset reporting
- Decision — Identify the 200,000-application `synthetic-v1` as the original stage-C release and the 400,000-application `synthetic-v2` as a later expanded release. State the v2 partitions as 280,000 train, 30,000 validation selection, 30,000 validation calibration, and 60,000 test wherever a document summarizes the current experiment.
- Rationale — The development plan correctly preserves the historical C-stage v1 checklist and separately records the later K-stage v2 experiment, but the dissertation reminder and release acceptance table presented 200,000 without identifying the version. That wording could make the thesis describe the wrong dataset size or conflate separate model evaluations.
- Consequences — Keep the historical C-stage checklist intact, clarify its v1 scope, and have thesis reporting cite the actual version, split, manifest, and evaluation report. Dataset size alone must not be described as evidence of real-world validity.
- Related results — [R188](./RESULTS.md#r188--dataset-version-and-size-references-reconciled)

### 145 — Add advisor-provided thesis length and chapter-planning guidance

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation reminder, § 8, thesis writing map
- Decision — Record a planning target of about 100–120 pages for the main text (introduction, three chapters, conclusion), excluding appendices and supplementary material. Give approximate guidance of about 30 pages for Chapter 1 and 20–30 pages for Chapter 2; size Chapter 3 to the remaining space needed for a properly justified management solution. Include appendices at the end where required and permitted by university rules.
- Rationale — These proportions reflect the supervisor's advice recorded by the owner and make the reminder useful when drafting. The chapter guidance is approximate and must yield to the university's formal methodology. The management-problem thread should connect diagnosis to proposed action without presenting an unimplemented intervention as an observed company result.
- Consequences — The reminder now distinguishes core argument and evidence from supporting material suitable for appendices. It also requires evidence for claims about organizational interest, financial state and realized effects; unsupported benefits remain scenarios.
- Related results — [R189](./RESULTS.md#r189--thesis-volume-structure-and-appendix-guidance-added)

### 146 — Apply the supervisor's implementation and financial-scoping guidance

- Date and phase — 2026-12-26, dissertation implementation and business-case planning
- Step and plan reference — Dissertation reminder, § 3.1, § 3.3, and § 9
- Decision — Plan a proposed organizational implementation in four stages across three quarters and within one year: process preparation, target-process setup and user training, limited pilot and adjustment, then outcome review and scale-up decision. Present cost structure and an approximate, assumption-based efficiency assessment; do not make NPV/ЧДД, IRR or payback calculations mandatory. Preserve the supervisor's recorded “МПВ” wording and require its expansion to be confirmed before final thesis use.
- Rationale — The owner recorded the supervisor's direction as a sub-year, four-stage implementation across three quarters, with cost structure and an approximate efficiency estimate rather than an “МПВ” calculation. The existing reminder had detailed risk, legal, discipline and diagram requirements, but allowed investment metrics conditionally and did not encode this exact schedule.
- Consequences — The proposed schedule must show durations, stage outputs, owners, dependencies and go/no-go conditions in a Gantt/WBS. Financial values must disclose sources and assumptions and must not be presented as realized company savings. Existing risk, legal and diagram guidance remains in force.
- Related results — [R190](./RESULTS.md#r190--supervisor-implementation-and-financial-guidance-added)

### 147 — Keep the thesis financial estimate simple and interpretable

- Date and phase — 2026-12-26, dissertation business-case clarification
- Step and plan reference — Dissertation reminder, § 3, § 3.1, and § 3.3
- Decision — Replace the unexplained “МПВ” note with a modest financial-estimation scope: summarize major one-time and recurring costs, use a few transparent scenarios and simple calculations where supported (for example, estimated time saved × case volume × hourly cost), label confirmed values versus estimates/assumptions, and explain the approximate expected efficiency. Do not require a deep NPV/ЧДД, IRR, discounted-cash-flow or payback model unless the supervisor or university methodology explicitly asks for one.
- Rationale — The owner cannot currently confirm what “МПВ” meant. The intended guidance is to give enough financial reasoning to understand the proposal's approximate costs and likely efficiency without overbuilding a financial model or presenting unsupported precision.
- Consequences — Keep the calculation auditable and proportionate to available evidence. Synthetic model metrics and scenario savings remain separate from measured company outcomes.
- Related results — [R191](./RESULTS.md#r191--financial-estimation-scope-simplified)

### 148 — Add a concise plain-text command sheet at the repository root

- Date and phase — 2026-12-26, repository usability
- Step and plan reference — Root-level command discoverability
- Decision — Add `COMMANDS.txt` with short Russian explanations for environment setup/activation/deactivation, app start/stop, opening the built macOS app, project checks, notebooks, and the long dataset-generation/model-training commands. Keep detailed command guidance in `COMMANDS.md` and `docs/SETUP.md`.
- Rationale — The owner asked for a plain-text quick reference with concise explanations. A short file can be read directly from the repository root and distinguishes normal app use from long research runs without duplicating detailed procedures.
- Consequences — Check commands against the existing scripts when their interfaces change. Keep local credentials out of the command sheet and refer to the ignored `.env.local` only as a local settings location.
- Related results — [R192](./RESULTS.md#r192--root-plain-text-command-sheet-added)

### 149 — Link the dissertation reminder to official GUAP master's thesis requirements

- Date and phase — 2026-12-26, dissertation formatting resources
- Step and plan reference — Dissertation reminder, opening reference section
- Decision — Add official GUAP links for the academic-documentation index, master's thesis title/assignment template, GUAP RDO 3.160 VКР regulation, supervisor review/reviewer forms, GUAP-referenced GOST standards, and the bibliography example. State that the programme's current GIA may add requirements and is to be checked before submission.
- Rationale — The user needs a reliable entry point to the exact GUAP materials for a master's VКР. The official study-documentation page separates master's VКР forms from unrelated course-work title sheets and links the current study standards. RDO 3.160 (2023) contains master's title form V.4 and task form G.4, plus structure, defense and supporting-form requirements. A programme-specific GIA may add requirements, so the general reminder must not present its links as a substitute for local instructions.
- Consequences — Prefer the linked official GUAP sources over copied or older templates. Recheck the official page before final formatting because normative pages and forms can change. Do not add the student's institute or department identity to this reference section.
- Evidence — [GUAP academic documentation](https://guap.ru/regdocs/docs/uch) · [GUAP RDO 3.160 (2023)](https://docs.guap.ru/smk/3.160.pdf) · [GUAP academic regulations index](https://guap.ru/quality/lna_vo)
- Related results — [R193](./RESULTS.md#r193--official-guap-thesis-resources-added)

### 150 — Add GUAP presentation guidance and reconcile the thesis page target

- Date and phase — 2026-12-26, dissertation defense preparation
- Step and plan reference — Dissertation reminder, official GUAP references and § 8 thesis volume planning
- Decision — Link the official GUAP 16:9 PowerPoint template and summarize RDO 3.160 § 6/§ 9 presentation guidance: title slide fields, recommended content flow, slide numbering, consistent readable design, 10-minute master's defense report as the general recommendation, rehearsal, and optional printed handouts. State that the programme GIA determines detailed slide requirements and whether the branded template is mandatory. Preserve the supervisor's 100–120-page text target while noting that RDO 3.160 § 5.9 recommends 70–110 A4 sheets for a master's VКР excluding references and appendices; flag 111–120 for confirmation against the programme GIA.
- Rationale — The user needs a presentation template and defense guidance. The official regulation supplies broad slide guidance but delegates exact structure to the programme GIA. Its recommended VКРМ volume has an upper bound below the supervisor's top-end range, so the reminder should expose the overlap rather than silently present conflicting limits as one rule.
- Consequences — Use the 16:9 deck as an optional starting point, follow the programme-specific requirements, and confirm page counts above 110 before drafting to that extent.
- Evidence — [GUAP firm style and presentation template](https://guap.ru/brand) · [RDO 3.160 (2023)](https://docs.guap.ru/smk/3.160.pdf) · [GUAP academic regulations index](https://guap.ru/quality/lna_vo)
- Related results — [R194](./RESULTS.md#r194--presentation-guidance-and-volume-reconciliation-added)

### 151 — Draft a page-planned dissertation table of contents

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation reminder and GUAP RDO 3.160
- Decision — Add a separate dissertation-folder Markdown draft with a complete hierarchical table of contents and provisional page starts. Allocate approximately 110 pages from introduction through conclusion (pages 7–116), references from page 117, and appendices beginning at page 125. Include management diagnosis, synthetic-data/model evidence, strategy, implementation, risks, law, cost structure, effectiveness scenarios, KPIs, and appendices. Keep all detailed page numbers explicitly provisional.
- Rationale — The owner requested a fully structured contents plan ending around page 125. Counting front matter and references toward the total makes a 125-page pre-appendix document compatible with the GUAP recommendation of 70–110 A4 sheets for the main VКР text; the supervisor's 100–120-page text target still needs programme confirmation above 110.
- Consequences — The draft must remain subordinate to the approved assignment and programme GIA. Replace page starts with Word-generated contents after drafting. Do not present provisional pagination as a GUAP requirement.
- Related results — [R195](./RESULTS.md#r195--page-planned-dissertation-contents-draft-added)


### 152 — Keep the dissertation contents file focused

- Date and phase — 2026-12-26, dissertation structure planning
- Step and plan reference — Dissertation contents draft
- Decision — Remove explanatory preamble, GUAP volume commentary, reminder links, and the limitations section from the contents file. Keep only the contents and the planned section content.
- Rationale — The owner requested a compact document containing just the table of contents and its explanatory section summaries.
- Consequences — Keep any necessary project rationale and verification notes in the project decision/result logs, not in the dissertation-facing contents file.
- Related results — [R196](./RESULTS.md#r196--dissertation-contents-file-simplified)


### 153 — Cite the author's own relevant publications

- Date and phase — 2026-12-26, dissertation writing guidance
- Step and plan reference — Dissertation reminder, source use
- Decision — Add a concise checklist item reminding the author to list their own articles, presentations, or previously published work when used and cite them in the relevant dissertation text.
- Rationale — The bibliography should account for sources actually used, including relevant work authored by the student.
- Consequences — Add only applicable works and format them under the current GUAP requirements.
- Related results — [R197](./RESULTS.md#r197--own-publication-citation-reminder-added)


### 154 — Make own-work citation reminder unconditional

- Date and phase — 2026-12-26, dissertation writing guidance
- Step and plan reference — Dissertation reminder, source use
- Decision — Rephrase the own-publication reminder as a direct instruction to use and cite the author's own articles and works, without conditional wording.
- Rationale — The owner clarified this is a required reminder, not an optional instruction applying only when such works are already used.
- Consequences — The dissertation reminder now explicitly prompts the author to use their own publications and cite them in the text and bibliography.
- Related results — [R198](./RESULTS.md#r198--own-work-citation-reminder-made-direct)


### 155 — Explain synthetic-v2 factor signals without retraining

- Date and phase — 2026-12-26, model interpretation
- Step and plan reference — Synthetic-v2 K3/K5 analysis outputs
- Decision — Add a factor-analysis report and notebook combining checksum-matched frozen-model Q explanations by recruitment stage with match-stage, role-family correlations against generated potential Q. Use cached D3 feature snapshots and stored D4 explanations; do not fit or tune models.
- Rationale — Existing synthetic-v2 work showed train-only univariate associations but did not present frozen-model feature contribution across stages alongside role-family factor patterns. The generator's evidence weights and model SHAP ranking also differ, so readers need both measures and their distinction.
- Consequences — Present SHAP as model behavior relative to its neutral reference, correlations as marginal synthetic-data associations, and generator weights as scenario settings. Do not treat any of them as causal effects or hiring rules.
- Related results — [R199](./RESULTS.md#r199--synthetic-v2-factor-analysis-added)


### 156 — Prepare a compact dissertation presentation visual pack

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, 7–10 minute dissertation defense
- Decision — Store presentation visuals in the root-level `presentation/photos/` and `presentation/animations/` folders, and keep their generator in the root-level `presentation_scripts/` folder. Build a small set from existing project reports and model records.
- Rationale — A short defense needs a few legible visuals covering the workflow, synthetic dataset, training, model comparison, test results, factors and management rollout. Reusing saved outputs keeps presentation figures aligned with the evaluated project.
- Alternatives — A single unstructured asset folder would mix still figures and GIFs. Recreating charts manually in slides could introduce mismatched values or labels.
- Consequences — The pack includes aggregate comparisons and a representative learning animation; detailed metrics remain in the model reports. Synthetic results must be described as scenario-specific and not as validated real-hiring accuracy.
- Verification plan — Rebuild assets from project reports, inspect representative PNG/GIF output and check the repository diff.
- Related results — [R200](./RESULTS.md#r200--presentation-visual-pack-created)
- Related decisions — [155](#155--explain-synthetic-v2-factor-signals-without-retraining)


### 157 — Add GUAP-palette dissertation icons and explanatory animations

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, explanatory and decorative visuals
- Decision — Add a second presentation-asset generator for data-backed chart animations, conceptual management-process animations, and a set of 14 section icons based on the official GUAP visual guidance.
- Rationale — The dissertation covers technical and managerial subjects including recruitment, model evaluation, factors, risk, law, costs and implementation. Short animations and a consistent icon vocabulary help introduce those topics and reveal results during a brief defense.
- Alternatives — Applying the university palette to every analytical chart would reduce continuity with the existing PRISM-AI graphics. A single generic illustration would not cover the dissertation's distinct themes.
- Consequences — Section icons use the GUAP blue-to-purple signature gradient with restrained red accents and consistent rounded strokes. Data animations retain the existing analytical palette and use values from stored reports. Conceptual risk and finance animations display structure only and do not invent scores or amounts.
- Verification plan — Rebuild the extended pack, validate every generated SVG and image file, inspect representative animations, and check the Git diff.
- Related results — [R201](./RESULTS.md#r201--additional-animations-and-guap-palette-icons)
- Related decisions — [156](#156--prepare-a-compact-dissertation-presentation-visual-pack)

### 158 — Add light-background presentation variants

- Date and phase — 2026-12-26, dissertation presentation preparation
- Step and plan reference — Presentation materials, support for light slide backgrounds
- Decision — Generate light-background counterparts for every dark static presentation visual and informational GIF, using a `-light` filename suffix. Keep the existing dark files as the default variants.
- Rationale — The dark visuals are hard to read on white slides and do not fit every presentation theme. Matching light variants let the same content be used on either background without manually restyling slides.
- Consequences — Eight static visuals have light PNG and SVG versions, and ten informational GIFs have light counterparts. The section icons and overview already use white backgrounds, so they remain single-copy assets.
- Verification plan — Rebuild both asset groups, parse generated SVG files, verify PNG/GIF files and frame counts, inspect a representative light visual, and check the repository diff.
- Related results — [R202](./RESULTS.md#r202--light-background-presentation-variants-added)
- Related decisions — [156](#156--prepare-a-compact-dissertation-presentation-visual-pack), [157](#157--add-guap-palette-dissertation-icons-and-explanatory-animations)

### 159 — Keep a curated dissertation-publication list

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, use and cite the author's own publications
- Decision — Create one root-level `my_publications/README.md` with consecutively numbered bibliographic records for the author's published works that directly or indirectly support the dissertation. Link each record to a publisher page, proceedings, article, or DOI. Do not copy or attach publication files.
- Rationale — A focused list makes relevant work easy to review when writing the dissertation while keeping the dissertation reminder unchanged and avoiding a copy of the publication calendar in the repository.
- Consequences — The list includes direct HR and recruitment work plus clearly marked adjacent work on workforce, adaptation, management, synthetic data, AI and digital infrastructure. The source Excel calendar is removed after extraction and is not committed. Forthcoming work without published output data is excluded.
- Verification plan — Check bibliography numbering, links, the single-file folder requirement, removal of the root workbook, and the repository diff.
- Related results — [R203](./RESULTS.md#r203--curated-dissertation-publication-list-created)
- Related decisions — [154](#154--make-own-work-citation-reminder-unconditional)

### 160 — Include the forthcoming competency-stability article as pending

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, use and cite the author's own publications
- Decision — Keep the author's article “Professional stability and risk of competency loss: conditions for development and professional stagnation” in the curated list as an expected, not yet published, item for issue 141 (January 2027). Do not invent page numbers or final publication metadata.
- Rationale — The owner clarified that this work is expected in issue 141 and must be listed even before release. A distinct pending status preserves that information without presenting the article as already published.
- Consequences — The list now contains 20 numbered items, including 19 published records and one expected record. The issue schedule is linked; final pages and citation details can be updated after publication. Remove the source workbook after extraction and do not commit it.
- Verification plan — Check the issue 141 schedule, the pending status and numbering, and confirm that the source workbook is absent from the root and Git index.
- Related results — [R204](./RESULTS.md#r204--forthcoming-issue-141-article-added-as-pending)
- Related decisions — [159](#159--keep-a-curated-dissertation-publication-list)


### 161 — Separate the dissertation bibliography and correct the pending issue number

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, bibliography preparation
- Decision — Rename `my_publications/` to `dissertation_bibliography/`; keep the author's numbered records in `my_publications.md` and add external references in `sources.md`. Record the expected article in issue 140.
- Rationale — Separate the author's works from the broader bibliography, keep both lists easy to locate, and use the issue number confirmed by the author. Bibliography files contain citation records without relevance notes or explanatory paragraphs.
- Consequences — The folder contains two Markdown files. External sources are grouped by the named instructors, followed by additional Russian, foreign, legal and statistical sources.
- Verification plan — Check consecutive numbering, issue 140, source grouping, absence of explanatory paragraphs, and removal of the previous folder name.
- Related results — [R205](./RESULTS.md#r205--dissertation-bibliography-separated-and-corrected)
- Related decisions — [159](#159--keep-a-curated-dissertation-publication-list), [160](#160--include-the-forthcoming-competency-stability-article-as-pending)


### 162 — Separate organization, economic and legal sources

- Date and phase — 2026-12-26, dissertation source preparation
- Step and plan reference — Dissertation reminder, organization analysis and legal/economic evidence
- Decision — Add `company_sources.md` as the third file in `dissertation_bibliography/`. Move legal and statistical references out of `sources.md` and collect organization-specific, financial, industry, labor-market and legal sources in the new file.
- Rationale — Company evidence, financial statements, market context and applicable law are different source classes from textbooks and research literature. A dedicated file keeps these working references easy to find and avoids duplicating citations.
- Consequences — The file identifies the target company by INN and OGRN and lists primary registry/reporting services, company materials, market statistics, labor-market data, legal acts and plumbing-related professional standards.
- Verification plan — Check all three bibliography files, confirm the target-company identifiers and current professional-standard numbers, verify numbering and links, and run `git diff --check`.
- Related results — [R206](./RESULTS.md#r206--organization-economic-and-legal-source-list-added)
- Related decisions — [161](#161--separate-the-dissertation-bibliography-and-correct-the-pending-issue-number)

### 163 — Collect GUAP master's submission requirements

- Date and phase — 2026-12-28, dissertation preparation
- Decision — Keep the university rules, master's forms, bibliography examples and general slide template together in dissertation_requirements.
- Rationale — Separate program-specific conditions from university-wide rules and keep blank forms apart from completed work.
- Related results — R207

### 164 — K5 paired model intervals

- Date and step — 2026-12-29, K5 paired model intervals
- Decision — Generate bootstrap column labels from the same ordered targets as the values.
- Rationale — A separately maintained header placed Q improvements under A.
- Related results — R208

### 165 — K6 code maintenance

- Date and step — 2026-12-29, K6 code maintenance
- Decision — Apply Ruff import fixes and formatting across Python scripts and notebooks.
- Rationale — Consistent formatting restores the repository checks while preserving model outputs.
- Related results — R209

### 166 — K6 current model cards

- Date and step — 2026-12-29, K6 current model cards
- Decision — Document active synthetic-v2-20261215 outcomes and vacancy projections separately from fresh-v1.
- Rationale — Earlier cards mixed a model identifier with the version of its training dataset.
- Related results — R210

### 167 — K6 packaged cold start

- Date and step — 2026-12-29, K6 packaged cold start
- Decision — Allow up to 120 seconds for first startup and preserve the original verifier error if shutdown also times out.
- Rationale — The first launch under load exceeded the original startup budget. A cleanup exception hid the underlying timeout.
- Related results — R211

### 168 — Management evaluation protocol

- Date and step — 2026-12-29, Management evaluation protocol
- Decision — Freeze six role families by four evidence states and a training-only lookup before examining case errors.
- Rationale — Separating a deterministic paired comparison from operator timing prevents simulated productivity claims.
- Related results — R212

### 169 — K6 repository validation

- Date and step — 2026-12-29, K6 repository validation
- Decision — Restrict the high-entropy exemption to entire JSON PNG image lines with a PNG signature and end marker.
- Rationale — The scanner classified twelve embedded Jupyter plots as credentials. Decoding and verifying the images confirmed these are PNG outputs. Other notebook lines remain scanned.
- Related results — R213

### 170 — K6 macOS release assets

- Date and step — 2026-12-29, K6 macOS release assets
- Decision — Package the local arm64 build, two complete synthetic cohorts, the engineering corpus, frozen test data, encoder, stage matrices and learned weights in separate archives. Keep third-party source downloads apart from upload assets.
- Rationale — Publishing training runs wholesale could expose local profiles or third-party records. Explicit input lists, registry checks and SHA-256 inventories allow independent downloads under 1.5 billion bytes per file.
- Related results — R214

### 171 — Paired management review and timing

- Date and step — 2026-12-29, Paired management review and timing
- Decision — Use the frozen test predictions and a lookup estimated on training rows. Validate injected omissions in the local API and keep participant timing and blind grades in an ignored directory.
- Rationale — A numerical comparison can be repeated from the existing synthetic experiment. Human reading time and judgement require actual participants.
- Related results — R215
