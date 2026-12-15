# Thesis evidence chain from problem to conclusion

```mermaid
flowchart TB
  Context[Company and labor-market context]
  Evidence[Verified external and internal evidence]
  Baseline[Defined process baseline and sample]
  Problem[Management problem and affected stakeholders]
  Causes[Evidence-backed causes plus explicit hypotheses]
  Criteria[Objectives, constraints and success criteria]
  Strategy[Recruitment / human-resource measures]
  Tool[PRISM-AI as decision support]
  Experiment[Synthetic model experiment and technical evaluation]
  Implementation[Proposed ownership, steps, resources and risks]
  Evaluation[Measured KPIs and evaluation design]
  Limits[Limits: synthetic data, unmeasured company outcomes, scope]
  Context --> Evidence --> Baseline --> Problem --> Causes --> Criteria
  Criteria --> Strategy --> Tool
  Tool --> Experiment
  Strategy --> Implementation --> Evaluation
  Experiment --> Limits
  Evaluation --> Limits
  Limits --> Conclusion[Conclusions matched to evidence strength]
```

The chain prevents a technical model score from being presented as proof that hiring effectiveness improved. Distinguish verified company facts, public-source observations, synthetic experiment results, and author assumptions at each step.

**References:** [Dissertation reminder](../../dissertation/DISSERTATION_REMINDER.md) · [Model evaluation](../../reports/synthetic/v2/models/evaluation.md) · [Development plan, product boundary](../DEVELOPMENT_PLAN.md)
