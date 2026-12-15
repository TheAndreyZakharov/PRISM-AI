# Desktop application architecture

```mermaid
flowchart LR
  subgraph Desktop[Tauri 2 desktop process]
    React[React + TypeScript screens]
    IPC[Restricted IPC commands]
    Native[Native file dialogs, Keychain, app-data profile]
    React <--> IPC
    IPC <--> Native
  end
  subgraph LocalService[Per-profile local API process]
    Loopback[127.0.0.1 + ephemeral session token]
    Guard[Validation, auth, idempotency, revision checks]
    Domain[Recruitment domain operations]
    Queue[Background job queue]
    ML[Local matching and inference]
    Providers[Provider adapters]
    Loopback --> Guard --> Domain
    Domain --> Queue
    Domain --> ML
    Queue --> Providers
  end
  React -->|HTTP loopback| Loopback
  Native -->|spawn service, choose profile, readiness| LocalService
  Domain --> DB[(SQLite profile database)]
  Domain --> Files[Private originals and derived files]
  Queue --> JobState[(Persisted job status)]
  Providers --> Market[Работа России]
  Providers --> ATS[Horilla]
  Providers --> Plane[Plane]
  Providers --> Cloud[Optional Cloudflare]
```

Tauri owns native capabilities and service lifecycle. The API owns business rules and profile persistence. The local workflow is not dependent on third-party services.

**References:** [Architecture](../ARCHITECTURE.md) · [Local API contract](../LOCAL_API_CONTRACT.md) · [Privacy and security](../PRIVACY_AND_SECURITY.md)
