# PRISM-AI repository map

| Path | Purpose |
| --- | --- |
| `apps/desktop/` | Tauri 2 desktop application: React/TypeScript UI and Rust native shell |
| `services/api/` | Local Python API, recruitment operations, import pipeline, integrations, and storage |
| `packages/contracts/` | OpenAPI contract, examples, and generated TypeScript API types |
| `ml/` | Source analysis, synthetic data generation, training, evaluation, and inference |
| `data/config/` | Versioned schemas, labels, feature definitions, and generator settings |
| `data/sources/` | Source registry, acquisition metadata, and split policies |
| `data/raw/`, `downloads/` | Project-local downloaded/source data; large/private inputs stay out of Git |
| `data/synthetic/` | Versioned generated synthetic releases |
| `notebooks/` | Executed analysis notebooks and reproducible research work |
| `reports/` | Dataset, model, product, and release evidence |
| `docs/` | Development plan, contracts, operating guides, decisions, results, and diagrams |
| `dissertation/` | Thesis-only materials and working documents, including the dissertation reminder; keep Word drafts and thesis figures here |
| `scripts/` | Environment setup, run, dataset-build, training, validation, and packaging commands |
| `.local/` | Ignored local credentials, profiles, caches, integration environments, and run artifacts |
| `dist/` | Current local application and versioned macOS release packages |

Useful starting points: [commands](COMMANDS.md) · [setup](docs/SETUP.md) · [architecture](docs/ARCHITECTURE.md) · [diagram index](docs/diagrams/00-index.md) · [development plan](docs/DEVELOPMENT_PLAN.md).

The root `README.md` is intentionally not used for project instructions or development notes.
