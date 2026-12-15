# System context and end-to-end data flow

```mermaid
flowchart TB
  subgraph Research[Development and research]
    Sources[Open datasets, dictionaries, public postings] --> LocalRaw[Project-local downloads and raw files]
    LocalRaw --> Profile[Source profiling and label checks]
    Profile --> Generator[Versioned synthetic generator]
    Generator --> Dataset[Unified synthetic release]
    Dataset --> Compare[Train, model selection and calibration]
    Compare --> Test[Held-out test after freeze]
    Test --> Artifacts[Reports, model card, lineage and model bundle]
  end
  subgraph Product[Local recruitment product]
    Recruiter[Recruiter] --> UI[Tauri + React UI]
    UI --> API[Loopback local API]
    API --> Store[(SQLite profile + private files)]
    Store --> Records[Vacancies, candidates, resumes, applications, history]
    Records --> Match[Evidence-to-requirement matching]
    Records --> Snapshot[Stage-aware feature snapshot]
    Artifacts --> Runtime[Local inference bundle]
    Snapshot --> Runtime
    Runtime --> Forecast[Prediction + interval + eligibility + provenance]
    Forecast --> UI
    Forecast --> Explain[Local feature attribution]
    Explain --> UI
    UI -->|explicit request and reviewed permitted fields| Cloud[Optional Cloudflare wording]
  end
  subgraph Optional[External services]
    API -->|public vacancy search| Trudvsem[Работа России]
    Trudvsem -->|dated market snapshot| Store
    UI -->|selected records after preview and consent| Horilla[Horilla export]
    Horilla -->|external IDs and delivery state| Store
    UI -->|generic recruiting action, opaque reference| Plane[Plane work item]
    Plane -->|external ID, URL and last returned state| Store
  end
  Frappe[Frappe HR] -. local synthetic API compatibility spike only .- Optional
  Store --> Backup[Encrypted backup and verified isolated restore]
```

Development-time public data feeds source analysis and synthetic generation; it is distinct from the owner's local candidate data. External writes are explicit and scoped. Cloud text explains an already computed local prediction; it does not recalculate it.

**References:** [Architecture](../ARCHITECTURE.md) · [Local API](../LOCAL_API_CONTRACT.md) · [Recruitment workflow](../RECRUITMENT_WORKFLOW.md) · [Development plan](../DEVELOPMENT_PLAN.md)
