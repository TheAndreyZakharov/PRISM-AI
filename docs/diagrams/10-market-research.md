# Market research snapshots

```mermaid
sequenceDiagram
  actor Recruiter
  participant UI as Market tab
  participant API as Local API
  participant Source as Работа России public API
  participant DB as Local profile
  Recruiter->>UI: Enter role/query, region and result count
  Recruiter->>UI: Choose enabled sources
  UI->>API: Start dated snapshot job
  API->>Source: Search text + region + limit/offset
  Source-->>API: Public vacancy cards and paging data
  API->>API: Normalize supported fields; retain source and timestamp
  API->>DB: Save query, found/saved counts and selected results
  API-->>UI: Snapshot, status and partial-result warnings
  Recruiter->>UI: Compare snapshot against local vacancy
  UI->>API: Request comparison
  API->>DB: Read vacancy requirements and the chosen source snapshot
  API-->>UI: Salary, experience and requirement summaries with n/date/source
```

```mermaid
flowchart TB
  Query[Role or specialty search] --> Search[Public vacancy search]
  Region[Region, result limit and pagination] --> Search
  Toggles[Source selection] --> Search
  Search --> Cards[Returned public postings]
  Cards --> Normalize[Normalize fields that are present]
  Normalize --> Snapshot[Persist dated source-specific snapshot]
  Snapshot --> Compare[Compare against selected local vacancy]
  Compare --> Visual[Salary range, experience and requirement summaries]
  Compare --> Caveats[Source, date, sample size, missing and partial data]
```

The public search is for vacancies, not private resumes. Sources remain separable in comparisons; missing salary data is not zero, and limited responses are marked as partial.

**References:** [Работа России API guide](../TRUDVSEM_API.md) · [Market adapter](../../services/api/integrations/market.py) · [Local API contract](../LOCAL_API_CONTRACT.md)
