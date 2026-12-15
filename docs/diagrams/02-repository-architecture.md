# Repository architecture

```mermaid
flowchart TB
  Repo[PRISM-AI repository]
  Repo --> Apps[apps/]
  Apps --> Desktop[desktop: React + TypeScript]
  Desktop --> Tauri[src-tauri: Rust shell, IPC, Keychain bridge]
  Repo --> API[services/api: Python local service]
  API --> Domains[vacancies, candidates, applications, forecasts, analytics]
  API --> Import[importing: parse, OCR, review, confirm]
  API --> Adapters[integrations: market, Horilla, Plane, explanation]
  API --> Storage[storage: export, encryption, backup, retention]
  API --> Schema[db schema and migrations]
  Repo --> ML[ml/]
  ML --> DataGen[data_generation]
  ML --> Features[features and text]
  ML --> Modeling[modeling, neural, training]
  ML --> Inference[inference]
  ML --> Evaluation[evaluation]
  Repo --> Data[data/]
  Data --> SourceMeta[sources: registry, acquisition, splits]
  Data --> Raw[raw and downloads: local ignored inputs]
  Data --> Config[config: schema, labels, features, generator]
  Data --> Release[synthetic releases]
  Repo --> Contracts[packages/contracts: OpenAPI, examples, generated types]
  Repo --> Scripts[scripts: environment, dataset build, training, checks]
  Repo --> Research[notebooks and reports]
  Repo --> Docs[docs: plans, contracts, guides, decisions, results, diagrams]
  Desktop --> Contracts
  API --> Contracts
  Scripts --> ML
  ML -->|frozen artifacts| Runtime[local app model bundle]
```

Product, research pipeline, source code, configuration, notebooks, reports and instructions live in one repository. Bulky generated files and credentials remain in ignored project-local storage, not in version control.

**References:** [Architecture](../ARCHITECTURE.md) · [Local API contract](../LOCAL_API_CONTRACT.md) · [Dataset/source guide](../DATASETS.md)
