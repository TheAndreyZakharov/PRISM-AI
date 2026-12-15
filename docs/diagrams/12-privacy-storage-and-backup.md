# Privacy, profile storage and backup

```mermaid
flowchart TB
  subgraph Device[Owner's local device]
    App[Desktop application]
    API[Loopback service + session token]
    DB[(SQLite profile)]
    Files[Private resume originals and derived documents]
    Keychain[macOS Keychain secrets]
    Env[Ignored local development env]
    Backup[Encrypted backup package]
    App --> API
    API --> DB
    API --> Files
    App --> Keychain
    Env --> API
    DB --> Backup
    Files --> Backup
  end
  API -->|anonymous query only| Market[Работа России]
  App -->|reviewed selected records| Horilla[Horilla]
  App -->|opaque generic task| Plane[Plane]
  App -->|previewed allowlisted explanation context| Cloud[Workers AI]
  API -. no general profile synchronization .- Device
  Backup --> Restore[Verify integrity and restore to isolated path]
  Restore --> Activate[Explicit profile switch after successful validation]
```

```mermaid
flowchart LR
  Request[Confirmed deletion or retention request] --> Scope[Resolve exact candidate/artifact scope]
  Scope --> Records[Delete candidate-owned database records]
  Records --> Docs[Remove originals, extracted text, indexes and caches]
  Docs --> Audit[Keep minimal action result; never copy resume/contact into logs]
  Preview[Age-based cleanup preview] --> Confirm[User confirmation]
  Confirm --> Cleanup[Remove only selected expired local files]
```

The local profile is the source of truth. Credentials are not bundled into the app or committed. Restore is validated separately before activation; external services receive only payloads specific to the explicit operation.

**References:** [Privacy and security](../PRIVACY_AND_SECURITY.md) · [Recruitment storage](../RECRUITMENT_STORAGE.md) · [Storage implementation](../../services/api/storage)
