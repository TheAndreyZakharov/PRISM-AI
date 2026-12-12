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
