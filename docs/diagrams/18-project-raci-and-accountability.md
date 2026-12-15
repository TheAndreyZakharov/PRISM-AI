# Project RACI and accountability

```mermaid
flowchart LR
  subgraph Work[Work packages]
    W1[Diagnose current recruitment process]
    W2[Define requirements and target process]
    W3[Prepare source and synthetic data]
    W4[Build and verify PRISM-AI]
    W5[Propose implementation and evaluation]
  end
  subgraph Roles[Role definitions to confirm]
    Author[Thesis author / developer]
    Supervisor[Academic supervisor]
    Company[Company sponsor or representative]
    HR[HR / recruiter subject expert]
    Manager[Hiring manager / technical expert]
    IT[IT / privacy reviewer if applicable]
  end
  Author -->|R: executes and documents| W1
  Author -->|R/A: designs and implements| W2
  Author -->|R/A: creates and analyzes| W3
  Author -->|R/A: develops and tests| W4
  Author -->|R: prepares proposal and metrics| W5
  Supervisor -. C: academic review .-> W1
  Supervisor -. C: method and structure review .-> W3
  Supervisor -. C: thesis review .-> W5
  Company -. C/I only if access is granted .-> W1
  HR -. C only if consulted .-> W1
  HR -. C only if consulted .-> W2
  Manager -. C only for job criteria .-> W2
  IT -. C only if assigned .-> W4
```

R = responsible for doing the work; A = accountable for the result; C = consulted; I = informed. The diagram deliberately does not assign actual company personnel: replace role labels with verified participants and record the real individual-work arrangement before presenting a final RACI in the thesis.

**References:** [Dissertation reminder, project management](../../dissertation/DISSERTATION_REMINDER.md) · [Development plan](../DEVELOPMENT_PLAN.md)
