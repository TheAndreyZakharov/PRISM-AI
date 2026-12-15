# Synthetic-v2 dataset construction

```mermaid
flowchart TB
  Evidence[Reviewed source aggregates + engineering role profiles] --> Config[generator_v2.yml + quality_labels_v2.yml]
  Config --> Population[Candidates, vacancies and applications]
  Population --> Professional[Skills, experience, qualification and role text]
  Professional --> Match[Vacancy requirement matching evidence]
  Population --> Funnel[Application and stage-event histories]
  Match --> StageInputs[Feature snapshots available at each stage]
  Funnel --> Employment[Simulated post-hire observations]
  Professional --> Employment
  Employment --> Targets[P, R12, A, V and Q labels]
  Targets --> Observation[Cutoff-aware observation and censoring]
  Observation --> Release[400,000 application release]
  Release --> Train[Train 280,000]
  Release --> Select[Validation selection 30,000]
  Release --> Cal[Validation calibration 30,000]
  Release --> Test[Held-out test 60,000]
  Release --> Manifest[Seed, schema, config hash, checksums, counts and split membership]
```

```mermaid
flowchart LR
  Role[Role family and seniority] --> Vacancy[Vacancy requirements]
  Candidate[Skills, relevant experience, qualification] --> Evidence[Professional evidence signal]
  Vacancy --> Match[Candidate-vacancy matching]
  Candidate --> Match
  Evidence --> Outcomes[Simulated outcomes]
  Match --> Snapshot[Stage-specific observable inputs]
  Latent[Small latent term] --> Outcomes
  Noise[Independent residual noise] --> Outcomes
  Cutoff[Observation cutoff] --> Censor[Unknown/censored remains unknown]
  Outcomes --> Censor
  Censor --> Labels[Targets with provenance]
```

This release is a generated scenario, not a union of source records. Its outcome coefficients are explicit educational assumptions, not empirical causal estimates about ООО «Термоцентр».

**References:** [v2 generator configuration](../../data/config/generator_v2.yml) · [Quality labels](../../data/config/quality_labels_v2.yml) · [Evaluation report](../../reports/synthetic/v2/models/evaluation.md)
