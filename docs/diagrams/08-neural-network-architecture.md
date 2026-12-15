# Neural-network architecture

```mermaid
flowchart TB
  Snapshot[One stage-specific feature snapshot]
  Snapshot --> Numeric[Numeric values]
  Snapshot --> Missing[Missingness masks]
  Snapshot --> Categorical[Categorical fields]
  Snapshot --> Text[Vacancy and resume vectors]
  Numeric --> NumTokens[Numeric value projection + field offset]
  Missing --> NumTokens
  Categorical --> CatTokens[Per-field categorical embeddings]
  Text --> TextTokens[Text projection + field identity]
  NumTokens --> Sequence[CLS + numeric + category + text tokens]
  CatTokens --> Sequence
  TextTokens --> Sequence
  Sequence --> Transformer[FT-Transformer: 4 blocks, d=128, 8 attention heads]
  Transformer --> Shared[Shared stage representation]
  Shared --> P[P: performance regression]
  Shared --> R[R12: retention binary logit]
  Shared --> A[A: adaptation binary logit]
  Shared --> V[V: ramp-up regression]
  P --> Calibrated[Calibrate R12/A; combine with fixed quality weights]
  R --> Calibrated
  A --> Calibrated
  V --> Calibrated
  Calibrated --> Q[Q: composite quality score]
```

```mermaid
flowchart LR
  Match[Match snapshot] --> M1[Stage-specific model weights]
  Screening[Screening snapshot] --> M2[Stage-specific model weights]
  Assessment[Assessment snapshot] --> M3[Stage-specific model weights]
  Interview[Interview snapshot] --> M4[Stage-specific model weights]
  Offer[Offer-sent snapshot] --> M5[Stage-specific model weights]
  M1 --> Family[Same FT-Transformer family; independently fitted per stage]
  M2 --> Family
  M3 --> Family
  M4 --> Family
  M5 --> Family
```

`Q` is derived from calibrated `P`, `R12`, `A`, and `V` using versioned weights; it is not a separate learned head in the packaged inference graph. Vacancy cost/time is handled by separate tabular models. Feature availability is stage-gated to prevent later information leaking into earlier predictions.

**References:** [Network architecture config](../../data/config/neural_architecture_v1.yml) · [Network implementation](../../ml/neural/models.py) · [Released model card](../../ml/artifacts/synthetic-v2-20261215/MODEL_CARD.md)
