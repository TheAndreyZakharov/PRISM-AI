# Recruitment and Work-Tracking Integration Compatibility

Research date: 2026-12-15. Sources are official product documentation/repositories. Local evidence is distinguished from documentation review.

| System | Self-hosted / edition | Documented API and records | Authentication / permission concerns | PRISM-AI fit and disposition |
|---|---|---|---|---|
| Horilla HR 2.5.0 | Self-hosted; tested release artifact at revision `df40aa19035f2ced2b136be5d32ce0526496f0d7`. | Versioned `/api/v1` endpoints cover companies, job positions, recruitments and candidates. PRISM-AI's selective export mapping intentionally supports only a documented subset. | JWT bearer; local export preview, explicit field/PDF consent and local link recovery. | **Accepted and locally live-tested.** Keep the existing isolated adapter and file-export fallback. Contract, denied/missing credentials, preview invalidation, retries after ambiguous remote writes and partial failures are covered by R074 / `tests/test_horilla_export.py`. |
| Frappe HR / HRMS | Self-hosted open-source HRMS. Official package lists v15 and v16; the latest image observed during research was v16.50.0. No local version pinned because the requested local smoke environment could not start. | Framework REST v2 is available starting with Framework v15. It exposes generic DocType CRUD. HR recruitment records include Job Opening, Job Applicant, Interview Type, Interview, Interview Feedback and Job Offer. | User API key/secret bearer token. Generic CRUD does not imply permission: every DocType write, submit action and workflow transition depends on the chosen user roles and record state. Interview feedback has interviewer-role constraints; offers depend on accepted applicants and HR configuration. | **Compatibility candidate, not locally accepted.** Official docs establish API shape and record concepts; they do not establish the required local permissions, required fields, transitions or attachment contract for a specific deployment. Local synthetic spike remains open because Docker daemon is unavailable and its installed desktop executable could not be launched. Do not enable an exporter before that spike passes. |
| Plane | Plane Cloud or self-hosted; API base differs by deployment. Work items are project issues/tasks, not ATS records. | REST v2 supports project work items. Its documented upsert endpoint uses `(external_source, external_id)` to create/update and returns `X-Plane-Upsert`; concurrent same-key writes need serialization. | `X-Api-Key`; task create requires `projects.work_items:write`. Handle 401/403/402/404/429 and respect `Retry-After`. | **Optional recruiter task link only.** Appropriate for generic internal actions attached to an opaque local application reference. Never transfer candidate details, resumes, interview notes, ratings or model forecasts. |
| OpenCATS | Self-hosted community ATS / recruiting CRM. The current official site provides install/admin documentation, community wiki and source repository. | Official docs confirm recruitment records and CSV export, but the reviewed public docs do not establish a supported stable REST contract for the records needed by PRISM-AI. | Would require a release-specific auth and permission spike; do not call internal endpoints by inference. | **Defer.** Revisit only if an officially supported API contract is documented for a pinned release. |
| Odoo Recruitment | Self-hosted/on-premise editions exist; external API is edition/plan-dependent. | Recruitment records live in Odoo models. Current v19 docs state external API access is only on Custom pricing plans; legacy XML/JSON-RPC APIs are scheduled for removal in later versions. | Odoo user access rights and external API plan entitlement; API contract is changing. | **Not shortlisted** for this personal, local project while its external API depends on a paid plan and the current API is in transition. |
| OrangeHRM Starter | Free, open-source, self-hosted Starter. Official REST API v2 docs say compatible with Starter 5.5+. | v2 uses `/api/v2`; the documentation exposes supported endpoint set and a recruitment module, but a complete PRISM-AI application/interview/offer mapping still needs a local contract spike. | OAuth 2.0 bearer access token. Version and route availability vary across older 5.x releases. | **Reserve alternative.** Better documented API than OpenCATS, but no local spike; do not claim compatibility or add an adapter yet. |

## Environment evidence

The workspace has 24 GiB free on the host volume. The Docker CLI is present, but `docker info` returns no server at `unix:///Users/andrey/.docker/run/docker.sock`. The installed `/Applications/Docker.app` bundle's LaunchServices entry did not start; both `open -a Docker` and opening the nested Docker Desktop executable failed to provide a daemon. No container deletion, cache cleanup, or host-wide installation was performed. This blocks a reproducible Frappe/OrangeHRM local-server compatibility spike in the current environment.

## Sources

- [Horilla HR release 2.5.0](https://github.com/horilla/horilla-hr/releases/tag/2.5.0)
- [Frappe REST API v2](https://docs.frappe.io/framework/user/en/guides/integration/rest_api)
- [Frappe Job Opening](https://docs.frappe.io/hr/job-opening)
- [Frappe Job Applicant](https://docs.frappe.io/hr/job-applicant)
- [Frappe interview management](https://docs.frappe.io/hr/interview-management)
- [Frappe Interview Feedback](https://docs.frappe.io/hr/interview-feedback)
- [Frappe Job Offer](https://docs.frappe.io/hr/job-offer)
- [Plane API introduction](https://developers.plane.so/api-reference/introduction)
- [Plane work-item upsert](https://developers.plane.so/api-reference/v2/work-items/upsert-work-item)
- [OpenCATS documentation](https://www.opencats.org/doc_index/)
- [Odoo 19 external API](https://www.odoo.com/documentation/19.0/developer/reference/external_rpc_api.html)
- [OrangeHRM Starter API](https://api-starter-orangehrm.readme.io/reference/get-started)
- [OrangeHRM Starter installation](https://starterhelp.orangehrm.com/hc/en-us/articles/5295915003666-OrangeHRM-Starter-Installation-Guide)
