# Analytics and evaluation

```mermaid
flowchart TB
  Events[Timestamped stage events] --> Funnel[Funnel counts and transition rates]
  Events --> Duration[Completed stage durations]
  Events --> OpenAge[Open-stage age and last known action]
  Apps[Applications, vacancy, role family] --> VacancyCompare[Compare vacancies and candidate cohorts]
  Requirements[Requirements and confirmed evidence] --> SkillView[Skill coverage and evidence gaps]
  Market[Market snapshots with source/date/n] --> MarketView[Salary, experience and requirement context]
  Outcomes[Observed and censored outcomes] --> ModelEval[Model metrics]
  Predictions[Versioned forecast snapshots] --> ForecastView[Score, uncertainty, eligibility, provenance]
  Funnel --> Filters[Meaningful date/vacancy/stage/family/source filters]
  Duration --> Filters
  OpenAge --> Filters
  VacancyCompare --> Filters
  SkillView --> Filters
  MarketView --> Filters
  Filters --> Drilldown[Actionable record drill-down]
  ModelEval --> Evidence[MAE, Brier, AUC, calibration, coverage, role slices]
  ForecastView --> Evidence
  Evidence --> Export[Scoped CSV, PNG or PDF]
```

```mermaid
flowchart LR
  Observation[Data observations] --> Definition[Versioned metric definition]
  Definition --> Denominator[Explicit denominator and sample size]
  Denominator --> Filters[Filter and cutoff semantics]
  Filters --> Aggregate[Aggregate with provenance]
  Aggregate --> Chart[Chart plus exact-value table]
  Chart --> Record[Record drill-down]
  Aggregate --> File[Export of same selected cohort]
```

Completed duration and current open-stage age are distinct. Predictions, observed outcomes, scenario estimates, and market summaries are separate evidence types. Missing values remain missing, not zero.

**References:** [Visualization audit](../../reports/product/visualization-audit.md) · [Analytics API](../../services/api/analytics.py) · [Development plan, § 18.1](../DEVELOPMENT_PLAN.md)
