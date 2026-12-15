# ATS, HRMS and task integrations

```mermaid
flowchart LR
  subgraph Core[PRISM-AI local core]
    Select[User selects action and records] --> Preview[Review payload and consent]
    Preview --> Store[(Local application and audit state)]
  end
  Preview -->|selected consented recruitment records| Horilla[Horilla ATS adapter]
  Horilla -->|external IDs, response, retry state| Store
  Preview -->|generic action, optional due date, opaque ID| Plane[Plane work-item upsert]
  Plane -->|task ID, URL, returned state| Store
  Trudvsem[Работа России] -->|public vacancy results inbound| Store
  Preview -->|explicit selected local data| File[File export fallback]
  File --> Store
  Frappe[Frappe HR v15] -. local synthetic API compatibility only; no product adapter .- Core
```

```mermaid
flowchart TB
  Start[Proposed outbound request] --> Gate{Explicit user selection and preview?}
  Gate -->|No| Stop[No remote write]
  Gate -->|Yes| Target{Destination}
  Target -->|Horilla| Map[Allowlisted ATS mapping and file consent]
  Target -->|Plane| Task[Generic task; no candidate/vacancy PII]
  Map --> Secret[Target-bound Keychain credential]
  Task --> Secret
  Secret --> Call[Bounded API request with errors and retries]
  Call --> Success[Persist external ID/link and status]
  Call --> Error[Show permission/rate/network/partial failure]
  Error --> Local[Core local workflow and file export remain usable]
```

Horilla is the accepted ATS exporter. Plane is a generic team-task link. Frappe HR's local compatibility test does not mean a PRISM-AI connector exists. No automatic two-way synchronization is represented.

**References:** [Integration compatibility report](../../reports/product/integration-compatibility.md) · [Horilla result](../RESULTS.md#r074--horilla-250-selective-export-verified-against-the-local-server) · [Plane result](../RESULTS.md#r178--plane-work-item-link-implemented-with-privacy-safe-upsert) · [Frappe result](../RESULTS.md#r183--frappe-hr-v15-local-synthetic-api-compatibility-verified)
