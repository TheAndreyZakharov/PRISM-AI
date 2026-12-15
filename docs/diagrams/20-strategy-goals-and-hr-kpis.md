# Strategy objectives and HR KPI logic

```mermaid
flowchart TB
  Strategic[Enterprise objective: reliable human-resource provision]
  Strategic --> Hiring[Recruitment objectives]
  Hiring --> Time[Reduce time to first qualified review]
  Hiring --> Evidence[Increase verified evidence for required skills]
  Hiring --> Experience[Improve candidate-process transparency]
  Time --> Activities[Process measures and interventions]
  Evidence --> Activities
  Experience --> Activities
  Activities --> Outputs[Operational outputs]
  Outputs --> KPI1[Median days to first review]
  Outputs --> KPI2[Share of applications with verified mandatory-skill evidence]
  Outputs --> KPI3[Stage conversion and stalled-application age]
  Outputs --> KPI4[Candidate communication timeliness, if recorded]
  KPI1 --> Outcomes[Observed organizational outcomes]
  KPI2 --> Outcomes
  KPI3 --> Outcomes
  KPI4 --> Outcomes
  Outcomes --> Retention[Observed retention at defined horizon]
  Outcomes --> Quality[Observed job-performance / probation measure]
  Outcomes --> Cost[Cost and time per confirmed hire]
  ModelMetrics[Model MAE, Brier, AUC and calibration] -. technical quality; not organizational impact .-> Activities
  Baseline[Measured baseline and cohort definition] --> Compare[Before/after or controlled evaluation]
  Outcomes --> Compare
  Compare --> Claim[Bounded conclusion with uncertainty and limitations]
```

Model performance is a technical indicator. Organizational effect requires a measured baseline, defined cohort and observation window, and actual post-implementation outcomes. If these data are unavailable, report proposed indicators and scenario expectations rather than observed impact.

**References:** [Dissertation reminder, metrics and effect evaluation](../../dissertation/DISSERTATION_REMINDER.md) · [Model metrics and labels](../METRICS_AND_LABELS.md) · [Synthetic model evaluation limits](../../reports/synthetic/v2/models/evaluation.md)
