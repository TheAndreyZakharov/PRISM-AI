# Market research snapshots

```mermaid
sequenceDiagram
  participant HR as Recruiter
  participant Screen as Market tab
  participant Service as Local service
  participant RR as Public vacancies API
  participant Profile as Local profile
  HR->>Screen: Enter role, region, and result count
  HR->>Screen: Choose enabled sources
  Screen->>Service: Start dated snapshot job
  Service->>RR: Search text, region, limit, and offset
  RR-->>Service: Public vacancy cards and paging data
  Service->>Service: Normalize supported fields and retain source/time
  Service->>Profile: Save query, counts, and selected results
  Service-->>Screen: Snapshot status and partial-result warnings
  HR->>Screen: Compare snapshot against local vacancy
  Screen->>Service: Request comparison
  Service->>Profile: Read local vacancy and selected snapshot
  Service-->>Screen: Salary, experience, and requirements with sample size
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
