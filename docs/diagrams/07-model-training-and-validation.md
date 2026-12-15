# Model experiment and validation lifecycle

```mermaid
flowchart LR
  Dataset[Immutable dataset manifest] --> Prep[Train-only preprocessors and text vectors]
  Prep --> Compare[Compare models at each recruitment stage]
  Compare --> Candidates[Dummy, classical, MLP, multitask FT-Transformer, FT-Transformer]
  Candidates --> Select[Choose on validation_select]
  Select --> Freeze[Freeze architecture, weights, seed and inputs]
  Freeze --> Calibrate[Fit R12/A calibration and cutoffs on validation_calibration]
  Freeze --> Radius[Set Q interval radius on calibration data]
  Calibrate --> Candidate[Frozen release candidate]
  Radius --> Candidate
  Candidate --> Test[Open held-out test once]
  Test --> Gates[Metric, coverage, role-slice and fairness gates]
  Gates --> Reports[Reports, curves, notebooks, model card and lineage]
  Gates -->|pass| Package[Independent replay and packaging]
  Gates -->|fail| NewRun[New experiment; do not tune against test]
```

```mermaid
flowchart TB
  Mask[Observed target masks] --> Loss[Masked task losses]
  Loss --> Fit[Fit on train]
  Fit --> Epochs[Epoch metrics and early stopping]
  Epochs --> Selection[Validation selection]
  Selection --> Calibration[Separate calibration fold]
  Calibration --> FinalTest[Held-out assessment]
  FinalTest --> Slices[Stage and professional-role slices]
  Slices --> Evidence[Baseline comparisons, calibration and fairness diagnostics]
```

The one-command training run creates a comparative training report. Calibration, final test, export, replay and packaged acceptance remain separately recorded gates; a training report alone is not a production release.

**References:** [Development plan, § 7 and § 17](../DEVELOPMENT_PLAN.md) · [Model metrics and label definitions](../METRICS_AND_LABELS.md) · [v2 evaluation](../../reports/synthetic/v2/models/evaluation.md)
