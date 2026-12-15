# Inference, uncertainty and explanations

```mermaid
sequenceDiagram
  actor Recruiter
  participant UI as Forecast screen
  participant API as Local API
  participant DB as Local profile
  participant Model as Frozen local bundle
  participant SHAP as Local attribution
  participant CF as Optional Cloudflare
  Recruiter->>UI: Request forecast for application checkpoint
  UI->>API: Queue prediction
  API->>DB: Load confirmed stage snapshot and source versions
  API->>Model: Check manifest/schema and infer P, R12, A, V
  Model-->>API: Stage scores
  API->>API: Calibrate probabilities; calculate Q, interval and eligibility
  API->>SHAP: Attribute Q against neutral reference
  SHAP-->>API: Grouped feature contributions
  API->>DB: Save immutable prediction and provenance
  API-->>UI: Score, interval, eligibility reason, date and model version
  opt Explicit cloud explanation after preview/confirmation
    UI->>API: Confirm permitted pseudonymized packet
    API->>CF: Existing forecast facts + limited contributions
    CF-->>API: Structured explanation with evidence IDs
    API->>API: Validate schema and IDs; use local fallback on error
    API-->>UI: Display explanation and request status
  end
```

```mermaid
flowchart LR
  Inputs[Eligible stage snapshot] --> Network[Local neural model]
  Network --> Components[P, R12, A, V]
  Components --> Composite[Weighted Q]
  Composite --> Interval[Q interval and coverage context]
  Inputs --> Attribution[Grouped interventional Shapley estimate]
  Reference[Neutral feature reference] --> Attribution
  Attribution --> Contributions[Local contribution list]
  Contributions --> LocalExplain[Local factual explanation]
  Contributions --> LLM[Optional constrained wording]
  Allowlist[Previewed allowlisted facts] --> LLM
  Schema[JSON schema + evidence-ID validation] --> LLM
  LLM -->|invalid/unavailable| LocalExplain
```

Contributions describe changes in this model output relative to the method's reference. They are not causal proof or a hiring recommendation. Ineligible or unsupported inputs return an explicit reason instead of a fabricated score; the recruiter makes the decision.

**References:** [Feature schema](../../data/config/stage_features_v1.yml) · [Inference implementation](../../ml/inference/stage_model.py) · [Development plan, § 7.3 and § 7.6](../DEVELOPMENT_PLAN.md)
