# Research sources and dataset lineage

```mermaid
flowchart LR
  Registry[Source registry and acquisition metadata] --> Download[Download to project-local ignored folders]
  Download --> Fingerprint[Hash, inventory, version and row/schema receipt]
  Fingerprint --> Split[Frozen group-aware split manifest]
  Split --> Notebook[Train-only profiling notebooks]
  Notebook --> Diagnostics[Source-specific label and distribution diagnostics]
  Diagnostics --> Review[Reviewed aggregate evidence and applicability]
  Review --> Parameters[Scenario parameter mapping]
  Parameters --> Generator[Versioned synthetic generator]
  Generator --> Synthetic[New synthetic people, vacancies and applications]
  Synthetic --> Manifest[Seed, config, checksums, counts and lineage]
  Manifest --> Training[Main end-to-end model experiment]
  Registry --> LabelMeaning[Original label meaning and source limits]
  LabelMeaning --> Review
  MissingSource[Unavailable or excluded source] -. recorded reason; no fabricated source rows .-> Registry
```

```mermaid
flowchart TB
  Rows[Source rows] --> Group[Group duplicates/identities before partition]
  Group --> Train[Train: fit transformations and source profiles]
  Group --> Select[Validation selection: choose candidate/settings]
  Group --> Cal[Validation calibration: fit calibration/thresholds]
  Group --> Test[Test: assess frozen candidate once]
  Train --> Outputs[Aggregates, executed notebooks, versions and n]
  Select --> Outputs
  Cal --> Outputs
  Test --> Outputs
```

Public source datasets retain their own target definitions. They inform diagnostics and scenario assumptions; they are not falsely concatenated into a single real-person training table. Synthetic data forms a separate coherent release with explicit assumptions.

**References:** [Dataset guide](../DATASETS.md) · [Source registry](../../data/sources/registry.yml) · [Development plan, data and ML sections](../DEVELOPMENT_PLAN.md)
