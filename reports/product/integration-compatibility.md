# Recruitment and Work-Tracking Integration Compatibility

Research date: 2026-12-15. Sources are official product documentation/repositories. Local evidence is distinguished from documentation review.

| System | Self-hosted / edition | Documented API and records | Authentication / permission concerns | PRISM-AI fit and disposition |
|---|---|---|---|---|
| Horilla HR 2.5.0 | Self-hosted; tested release artifact at revision `df40aa19035f2ced2b136be5d32ce0526496f0d7`. | Versioned `/api/v1` endpoints cover companies, job positions, recruitments and candidates. PRISM-AI's selective export mapping intentionally supports only a documented subset. | JWT bearer; local export preview, explicit field/PDF consent and local link recovery. | **Accepted and locally live-tested.** Keep the existing isolated adapter and file-export fallback. Contract, denied/missing credentials, preview invalidation, retries after ambiguous remote writes and partial failures are covered by R074 / `tests/test_horilla_export.py`. |
| Frappe HR / HRMS | Self-hosted open-source HRMS. Local pinned stack: Frappe 15.130.1, ERPNext 15.128.0, HRMS 15.64.12; official image digest and frappe_docker revision are recorded in R183/local evidence. | REST API v2 metadata/list/create/update/submit/upload verified against Job Opening, Job Applicant, Interview, Interview Feedback and Job Offer. This release exposes `Interview Round` and `Interview.scheduled_on` is set-once. | HR User can create/read/write Job Opening, Job Applicant and Interview, and create/submit Job Offer for an accepted applicant. HR User cannot create Interview Feedback (403); assigned Interviewer can create/submit it. Feedback cannot be submitted before the interview date. Private resume upload needs a follow-up PATCH of the private URL into `resume_attachment`. | **Local API compatibility verified for this pinned synthetic setup only (R183); no PRISM-AI adapter accepted or implemented.** Horilla remains the only ATS exporter. The Frappe release/configuration-specific requirements and attachment behavior are documented; do not infer compatibility for other versions or tenant configuration. |
| Plane | Plane Cloud or self-hosted; API base differs by deployment. Work items are project issues/tasks, not ATS records. | REST v2 supports project work items. Its documented upsert endpoint uses `(external_source, external_id)` to create/update and returns `X-Plane-Upsert`; concurrent same-key writes need serialization. | `X-Api-Key`; task create requires `projects.work_items:write`. Handle 401/403/402/404/429 and respect `Retry-After`. | **Optional recruiter task link only.** Appropriate for generic internal actions attached to an opaque local application reference. Never transfer candidate details, resumes, interview notes, ratings or model forecasts. |
| OpenCATS | Self-hosted community ATS / recruiting CRM. The current official site provides install/admin documentation, community wiki and source repository. | Official docs confirm recruitment records and CSV export, but the reviewed public docs do not establish a supported stable REST contract for the records needed by PRISM-AI. | Would require a release-specific auth and permission spike; do not call internal endpoints by inference. | **Defer.** Revisit only if an officially supported API contract is documented for a pinned release. |
| Odoo Recruitment | Self-hosted/on-premise editions exist; external API is edition/plan-dependent. | Recruitment records live in Odoo models. Current v19 docs state external API access is only on Custom pricing plans; legacy XML/JSON-RPC APIs are scheduled for removal in later versions. | Odoo user access rights and external API plan entitlement; API contract is changing. | **Not shortlisted** for this personal, local project while its external API depends on a paid plan and the current API is in transition. |
| OrangeHRM Starter | Free, open-source, self-hosted Starter. Official REST API v2 docs say compatible with Starter 5.5+. | v2 uses `/api/v2`; the documentation exposes supported endpoint set and a recruitment module, but a complete PRISM-AI application/interview/offer mapping still needs a local contract spike. | OAuth 2.0 bearer access token. Version and route availability vary across older 5.x releases. | **Reserve alternative.** Better documented API than OpenCATS, but no local spike; do not claim compatibility or add an adapter yet. |

## Environment evidence

The Frappe spike was completed locally in `.local/integrations/frappe-hr/`; see R183 and its ignored `compatibility-evidence.json`. Docker Desktop ran the pinned amd64 HRMS image under Apple Silicon emulation. MariaDB data uses the Docker-managed Linux case-sensitive volume `prism-frappe-hr-db-case-sensitive`, because the host APFS bind mount selected incompatible case behavior during Frappe setup. The compose file, site files/configuration, logs and synthetic local evidence stay within the ignored project-local folder. Services were stopped with `docker compose stop`, preserving the containers and data. R179 records an earlier preflight when the daemon was unavailable and is superseded by R183 for current acceptance status.

## Sources

- [Horilla HR release 2.5.0](https://github.com/horilla/horilla-hr/releases/tag/2.5.0)
- [Frappe REST API v2](https://docs.frappe.io/framework/user/en/guides/integration/rest_api)
- [Frappe Job Opening](https://docs.frappe.io/hr/job-opening)
- [Frappe Job Applicant](https://docs.frappe.io/hr/job-applicant)
- [Frappe interview management](https://docs.frappe.io/hr/interview-management)
- [Frappe Interview Feedback](https://docs.frappe.io/hr/interview-feedback)
- [Frappe Job Offer](https://docs.frappe.io/hr/job-offer)
- [Frappe Docker deployment repository](https://github.com/frappe/frappe_docker)
- [Plane API introduction](https://developers.plane.so/api-reference/introduction)
- [Plane work-item upsert](https://developers.plane.so/api-reference/v2/work-items/upsert-work-item)
- [OpenCATS documentation](https://www.opencats.org/doc_index/)
- [Odoo 19 external API](https://www.odoo.com/documentation/19.0/developer/reference/external_rpc_api.html)
- [OrangeHRM Starter API](https://api-starter-orangehrm.readme.io/reference/get-started)
- [OrangeHRM Starter installation](https://starterhelp.orangehrm.com/hc/en-us/articles/5295915003666-OrangeHRM-Starter-Installation-Guide)
