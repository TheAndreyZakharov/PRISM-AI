# Ishikawa cause analysis template for recruitment

```mermaid
flowchart LR
  Problem[Observed recruitment problem: define with evidence]
  People[People]
  Process[Methods and process]
  Requirements[Job requirements]
  Data[Information and data]
  Tools[Systems and tools]
  Market[External labor market]
  People -->|expert availability, role clarity, workload| Problem
  Process -->|handoffs, approval delays, inconsistent stages| Problem
  Requirements -->|unclear, excessive, unverified criteria| Problem
  Data -->|missing fields, inconsistent labels, delayed feedback| Problem
  Tools -->|duplicate entry, poor visibility, fragmented records| Problem
  Market -->|scarce skills, geography, competition, salary range| Problem
  Evidence[Evidence source, date, sample and confidence] --> Prioritize[Prioritize supported causes]
  Hypotheses[Unverified cause hypotheses] --> Validate[Plan interviews, document review or measurement]
  Problem --> Evidence
  Problem --> Hypotheses
  Validate --> Evidence
  Prioritize --> Strategy[Select measures linked to priority causes]
```

Replace the generic categories with causes supported by the company's actual records or interviews. Keep observed symptoms separate from hypothesized causes; do not present the diagram itself as proof that a cause exists.

**References:** [Dissertation reminder, Ishikawa and diagnosis](../../dissertation/DISSERTATION_REMINDER.md) · [Visualization/data evidence boundaries](../DEVELOPMENT_PLAN.md)
