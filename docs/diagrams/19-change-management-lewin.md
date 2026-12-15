# Change management using a Lewin-style sequence

```mermaid
flowchart LR
  subgraph Unfreeze[1. Prepare and explain]
    Baseline[Show documented current process and pain points]
    Stakeholders[Identify affected roles and concerns]
    Readiness[Assess readiness, constraints, and data availability]
    Baseline --> Stakeholders --> Readiness
  end
  subgraph Change[2. Introduce the proposed process]
    Target[Agree target workflow and role boundaries]
    Configure[Configure PRISM-AI and local data practices]
    Train[Train recruiters and technical reviewers]
    Pilot[Controlled evaluation with consent and human review]
    Target --> Configure --> Train --> Pilot
  end
  subgraph Refreeze[3. Stabilize and improve]
    Standard[Document approved procedures and ownership]
    Monitor[Review adoption, quality, time, and risks]
    Improve[Correct gaps and schedule reassessment]
    Standard --> Monitor --> Improve
  end
  Readiness --> Target
  Pilot --> Standard
  Improve -. feedback to diagnosis .-> Baseline
```

Treat this as an implementation proposal, not evidence that a change has already been deployed. Define training, communications, support, and adoption measures for the actual organization; do not assume acceptance or behavioral change.

**References:** [Dissertation reminder, implementation and resistance](../../dissertation/DISSERTATION_REMINDER.md) · [Recruitment workflow](../RECRUITMENT_WORKFLOW.md)
