# Resume import and vacancy matching

```mermaid
flowchart TB
  File[PDF, DOCX or TXT] --> Validate[Size, MIME and signature validation]
  Validate --> Draft[Private import draft]
  Draft --> Kind{Document content}
  Kind -->|Text PDF, DOCX, TXT| Extract[Local text extraction]
  Kind -->|Scanned PDF| OCR[Local Tesseract OCR with page/language metadata]
  Extract --> Parse[Field and professional-evidence suggestions]
  OCR --> Parse
  Parse --> Review[Recruiter reviews, edits and confirms]
  Review --> Candidate[(Candidate profile + original document)]
  Vacancy[Vacancy with versioned requirements] --> Compare[Requirement-to-evidence comparison]
  Candidate --> Compare
  Compare --> Evidence[Supported, absent or unverified evidence]
  Evidence --> MatchSnap[Application-specific matching snapshot]
  MatchSnap --> Forecast[Separate stage-aware outcome forecast]
  Forecast --> Decision[Human recruiter decision]
```

```mermaid
flowchart LR
  Requirement[Required skill and level] --> Compare[Compare with reviewed evidence]
  Fragment[Source text fragment and page/section] --> Compare
  Experience[Relevant duration and role context] --> Compare
  Compare --> State{Evidence state}
  State -->|supported| Support[Show evidence and matching rationale]
  State -->|not found| Gap[Show gap; absence is not proof of no skill]
  State -->|unreviewed or uncertain| Verify[Ask recruiter to verify]
  Support --> Snapshot[Versioned matching snapshot]
  Gap --> Snapshot
  Verify --> Snapshot
```

Parsing produces a draft until confirmed. Matching measures evidence against one vacancy and requirement version; it is not a future-performance forecast. Forecasting is separate and cannot automatically reject an applicant.

**References:** [Recruitment workflow](../RECRUITMENT_WORKFLOW.md) · [Import API contract](../LOCAL_API_CONTRACT.md) · [Import implementation](../../services/api/importing)
