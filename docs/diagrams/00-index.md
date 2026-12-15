# PRISM-AI diagrams

Flat collection of implementation-oriented diagrams. Each file contains its own Mermaid diagram. External, optional, research-only, and local flows are distinguished explicitly.

## Diagrams

- [System context and end-to-end flow](01-system-context.md)
- [Repository architecture](02-repository-architecture.md)
- [Desktop application architecture](03-application-architecture.md)
- [Recruitment workflow](04-recruitment-workflow.md)
- [Research sources and lineage](05-research-sources-and-lineage.md)
- [Synthetic-v2 dataset](06-synthetic-dataset.md)
- [Model training and validation](07-model-training-and-validation.md)
- [Neural-network architecture](08-neural-network-architecture.md)
- [Inference and explanations](09-inference-and-explanations.md)
- [Market research](10-market-research.md)
- [Integrations](11-integrations.md)
- [Privacy, storage and backup](12-privacy-storage-and-backup.md)
- [Analytics and evaluation](13-analytics-and-evaluation.md)
- [Release and macOS package](14-release-and-macos-package.md)
- [Resume import and matching](15-resume-import-and-matching.md)
- [Management diagnosis and strategy](16-management-diagnosis-and-strategy.md)
- [Stakeholders and influence](17-stakeholders-and-influence.md)
- [Project RACI and accountability](18-project-raci-and-accountability.md)
- [Change management](19-change-management-lewin.md)
- [Strategy objectives and HR KPIs](20-strategy-goals-and-hr-kpis.md)
- [Ishikawa recruitment cause analysis](21-ishikawa-recruitment-causes.md)
- [Thesis evidence chain](22-thesis-evidence-chain.md)
- [Implementation roadmap](23-implementation-roadmap.md)

```mermaid
flowchart LR
  Sources[Open research sources] --> Profiles[Profiles and evidence]
  Profiles --> Generator[Scenario generator]
  Generator --> Dataset[Versioned synthetic dataset]
  Dataset --> Training[Model experiments]
  Training --> Release[Verified local model bundle]
  Recruiter[Recruiter] --> Desktop[Tauri + React]
  Desktop --> API[Loopback local API]
  API --> Profile[(Private local profile)]
  Release --> API
  API -->|public vacancy query| Trudvsem[Работа России]
  Desktop -->|reviewed selected records| Horilla[Horilla ATS]
  Desktop -->|generic task and opaque reference| Plane[Plane]
  Desktop -->|previewed allowed explanation context| CF[Cloudflare Workers AI]
  Frappe[Frappe HR] -. synthetic local API test only; no PRISM-AI adapter .- API
```

Research data is not merged into personal candidate records. Numerical forecasts run locally. Frappe HR is a locally tested compatibility candidate, not an enabled connector.
