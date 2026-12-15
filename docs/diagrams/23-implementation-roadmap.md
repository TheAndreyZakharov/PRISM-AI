# Proposed implementation roadmap for the recruitment strategy

```mermaid
flowchart TB
  Diagnose[Measure current process and confirm causes] --> Criteria[Set goals, baseline definitions and success thresholds]
  Criteria --> Design[Design target workflow, roles and information controls]
  Design --> Prepare[Prepare requirements, local tool setup and training materials]
  Prepare --> Gate1{Readiness, consent, security and owner approval confirmed?}
  Gate1 -->|No| Resolve[Resolve gaps and revise design]
  Resolve --> Prepare
  Gate1 -->|Yes| Pilot[Run controlled, time-bounded human-reviewed pilot]
  Pilot --> Monitor[Collect process and candidate-experience indicators]
  Monitor --> Evaluate[Compare against baseline; review risks and unintended effects]
  Evaluate --> Gate2{Evidence supports continuing?}
  Gate2 -->|No| Improve[Revise or stop the proposed change]
  Improve --> Design
  Gate2 -->|Yes| Adopt[Document ownership and operational procedure]
  Adopt --> Review[Schedule periodic review and improvement]
  Review --> Diagnose
```

The sequence is a proposed management intervention, not a claim of rollout at ООО «Термоцентр». Select duration, owners, thresholds, and cohort only after access to company context and baseline data is established. A model evaluation gate is separate from the organizational-effect gate.

**References:** [Dissertation reminder, proposed implementation](../../dissertation/DISSERTATION_REMINDER.md) · [Release acceptance](../RELEASE_ACCEPTANCE.md)
