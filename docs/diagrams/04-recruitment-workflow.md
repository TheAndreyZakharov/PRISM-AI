# Recruitment workflow and application lifecycle

```mermaid
stateDiagram-v2
  [*] --> new: confirmed import or manual creation
  new --> screening: recruiter confirms screening
  screening --> assessment: applicable assessment
  screening --> interview: assessment marked not applicable
  assessment --> interview: result confirmed
  interview --> offer: decision confirmed and offer sent
  offer --> hired: actual start date confirmed
  new --> rejected: employer decision with reason
  screening --> rejected: employer decision with reason
  assessment --> rejected: employer decision with reason
  interview --> rejected: employer decision with reason
  offer --> rejected: employer withdraws offer
  new --> withdrawn: candidate withdraws
  screening --> withdrawn: candidate withdraws
  assessment --> withdrawn: candidate withdraws
  interview --> withdrawn: candidate withdraws
  offer --> withdrawn: candidate declines
  hired --> [*]
  rejected --> [*]
  withdrawn --> [*]
```

```mermaid
sequenceDiagram
  actor Recruiter
  participant UI as Desktop UI
  participant API as Local API
  participant DB as SQLite + private files
  Recruiter->>UI: Import resume or add candidate
  UI->>API: Upload and parse draft
  API->>DB: Save private draft and original
  API-->>UI: Suggested fields, warnings, possible matches
  Recruiter->>UI: Review and confirm
  UI->>API: Confirm selected rows
  API->>DB: Create/update candidate and application
  Recruiter->>UI: Confirm stage, assessment or outcome
  UI->>API: Write event with revision and idempotency key
  API->>DB: Validate transition and append event atomically
  API-->>UI: Updated state and history
```

The candidate-vacancy pair has one application. Stage transitions are recruiter-confirmed and revision-checked. A model never changes a hiring status. `hired` requires a confirmed actual start; outcomes after hiring are stored only when observed.

**References:** [Recruitment workflow](../RECRUITMENT_WORKFLOW.md) · [Storage model](../RECRUITMENT_STORAGE.md) · [Local API contract](../LOCAL_API_CONTRACT.md)
