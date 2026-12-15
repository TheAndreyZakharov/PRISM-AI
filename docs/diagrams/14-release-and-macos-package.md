# Release and macOS package

```mermaid
flowchart LR
  Frozen[Calibrated candidate + held-out test] --> Export[Export weights and preprocessors]
  Export --> Replay[Independent inference replay]
  Replay --> Hashes[Verify checksums, schema and lineage]
  Hashes --> Build[Build versioned .app in dist/releases]
  Build --> Acceptance[Packaged offline/isolated workflow acceptance]
  Acceptance --> Gate{All configured gates pass?}
  Gate -->|No| Keep[Do not activate; retain current active release]
  Gate -->|Yes| Register[Register model and evidence]
  Register --> Activate[Update active model alias and app link]
  Activate --> Verify[Verify embedded and active manifests]
  Verify --> Rollback[Retain versioned artifacts for rollback]
```

```mermaid
sequenceDiagram
  participant Builder as Local build
  participant App as Packaged app
  participant Profile as Isolated acceptance profile
  Builder->>App: Compile app and selected model bundle
  Builder->>App: Write release metadata and checksums
  App->>Profile: Launch using separate profile
  App->>Profile: Replay offline import, matching, forecast, export and restore flows
  Profile-->>Builder: Acceptance evidence or failure
  Builder->>App: Activate only after acceptance and manifest checks
```

The target is the owner's local macOS application. Public distribution, notarization, and installation on other people's machines are outside this personal-use scope.

**References:** [Release acceptance](../RELEASE_ACCEPTANCE.md) · [Setup and local build](../SETUP.md) · [Development plan, release flow](../DEVELOPMENT_PLAN.md)
