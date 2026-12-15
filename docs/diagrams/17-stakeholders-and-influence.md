# Stakeholders and influence in the proposed change

```mermaid
flowchart TB
  Change[Proposed recruitment-process improvement]
  Sponsor[Enterprise owner or authorized sponsor]
  HR[Recruiter / HR specialist]
  Manager[Hiring manager / technical expert]
  Candidate[Candidate / applicant]
  IT[Local IT or system administrator, if assigned]
  Researcher[Thesis author and PRISM-AI developer]
  External[Public vacancy source and optional ATS provider]
  Sponsor -->|sets objectives and approves resources| Change
  HR -->|defines workflow and reviews evidence| Change
  Manager -->|defines job requirements and validates skill evidence| Change
  Candidate -->|provides application data and receives process communication| Change
  IT -->|supports device, profile and local operations if applicable| Change
  Researcher -->|configures tool, documents assumptions and evaluates| Change
  External -->|provides public postings or selected exported records| Change
  Change --> Governance[Data minimization, human decision, access and feedback]
  Governance --> HR
  Governance --> Manager
  Governance --> Candidate
```

This is a stakeholder template for the proposed process, not a claim that these roles, authority relationships, or current systems have been confirmed at ООО «Термоцентр». Validate names, interests, influence, and involvement with company evidence or mark them as a proposed design.

**References:** [Dissertation reminder](../../dissertation/DISSERTATION_REMINDER.md) · [Privacy and security](../PRIVACY_AND_SECURITY.md) · [Integration boundaries](11-integrations.md)
