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
