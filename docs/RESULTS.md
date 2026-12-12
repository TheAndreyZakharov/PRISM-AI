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
