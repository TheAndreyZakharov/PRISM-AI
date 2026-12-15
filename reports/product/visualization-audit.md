# Recruiter Visualization Audit

Date: 2026-12-15
Scope: source/API/data-contract review; the desktop app was not opened manually.

## Question-to-view map

| Recruiter question | Data and denominator | Existing view | Gap / action |
|---|---|---|---|
| Where does the hiring pipeline lose applications? | Applications applied in the selected date range; transition conversion uses only records eligible to enter the next applicable stage. | Analytics funnel: reached counts, transitions, active-stage counts, share of cohort, and stage conversion. | No duplicate chart needed. Keep counts and conversion denominators explicit. |
| Which applications are taking longest, and what is currently stalled? | Stage transition events available by cutoff. Completed intervals use consecutive transition dates; a current open interval must use the latest available transition through the report cutoff. | Analytics `stage_duration` reports median/mean/percentiles and small-cohort completed intervals. | Open intervals and the last activity date were absent. Add per-application current-stage age and latest transition date to this report. |
| Which vacancies attract responses and how do they compare? | Applications by vacancy in selected period; active-stage counts; saved match-score observations; requirement revisions; salary and fill-time measures. | Vacancy comparison chart, vacancy/application drill-down, filters, exports. | No duplicate chart needed. Keep metric units separate and label missing observations. |
| Are candidate skills evidenced against vacancy needs? | Versioned vacancy criteria and latest criterion evidence available by cutoff; each evidence status is counted within its vacancy/requirements version. | Skill coverage chart/heatmap and application drill-down. | No duplicate chart needed; unknown evidence must remain distinct from unmet evidence. |
| What requirements and skill gaps are common? | Requirement criteria and evidence by vacancy/version. | Vacancy requirement counts and skill coverage. | Data represents configured requirements and entered evidence; do not imply market-wide skill prevalence. |
| How does a vacancy's salary compare with the market snapshot? | Local vacancy salary plus snapshot source, capture date, listing count and provider-normalized market aggregates. | Market salary ranges and experience/skill comparisons. | Existing. Keep sources and tax/coverage caveats visible; no cross-source pooling. |
| Which candidate sources yield useful applications? | `Application.source` is available and can filter supported reports. | Source filter exists; volume and outcomes can be inspected by a selected source. | No source-quality chart: source-level outcome denominators and sample support need a dedicated, carefully defined metric before claims about quality. |

## Implementation decision

The evidenced gap with complete source fields is the age of active applications in their current stage and the timestamp of their latest available transition. Extend the existing stage-duration report so the user can compare completed intervals with open intervals without mixing their populations. Use the same application cohort and cutoff, include each active application once, and make drill-down open that application. A source-effectiveness chart is deferred because the existing model does not establish a single outcome denominator appropriate for all stages and sources.
