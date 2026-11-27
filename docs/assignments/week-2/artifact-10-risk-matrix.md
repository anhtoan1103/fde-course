# Artifact 10 (Optional) · Risk Assessment Matrix

**Scale:** Likelihood (L) 1–5 × Impact (I) 1–5 · **1–5** Low · **6–15** Med/High · **16–25** Critical · Owners: FDE-A / FDE-B = the two pilot engineers.

| ID | Category | Failure mode | L | I | Score | Early signal | Mitigation | Kill switch | Owner |
|---|---|---|:-:|:-:|:-:|---|---|---|---|
| R1 | Technical & Data | Async refactor is bigger than planned (it was sized at 5.5 eng-weeks in 2025, `ADR-2025-019`) | 4 | 4 | **16** | B4 not merged by day 4 of Week 2 | Backend async + polling only; no SSE; v1 path kept | `ats.v2_async_eval` off → v1 for that tenant | FDE-A |
| R2 | Commercial & Stakeholder | Carbon's security hold isn't lifted in time → $285K renewal slips | 3 | 5 | **15** | SH-4 hasn't accepted the RLS/redaction evidence pack by end of Week 3 | pgTAP report, redaction test log and audit-log sample sent to SH-4 in Week 2; demo the `exec_band_L9` block live | Renew on approvals + guest links only, with AI scoring flagged off for Carbon | FDE Lead + SH-1 |
| R3 | AI & FinOps | Cache hit stays < 90% → cost > $0.08/run, margin under floor | 3 | 4 | **12** | Daily cache-hit < 80% or cost/run > $0.10 | Key on normalized CV hash + JD version; compact model for extraction | Tenant token quota → BM25 fallback | FDE-B + FinOps |
| R4 | User & Adoption | Carbon recruiters keep using `Carbon_Matrix_Hire_Tracker_v14.xlsm` | 3 | 4 | **12** | < 80% of Carbon requisitions approved in-app per week | SH-6 Khanh Bui leads UAT; import in-flight tracker rows; one policy per branch type | Keep `reconcile-csv` alive (read-only) until adoption ≥ 80% | FDE-A + SH-6 |
| R5 | Technical & Data | Expand migration or trigger change breaks payroll for `hcm_coupled` tenants | 2 | 5 | **10** | Payroll dry-run exceptions; `alembic check` / CI FK rule fails | `tenant_mode` CHECK keeps HCM integrity; no DDL in freeze; Argo canary | Alembic downgrade + flag off; legacy SFTP daemon untouched | SH-2 Duc Tran |
| R6 | Technical & Data | RLS misconfiguration leaks across tenant, pod or `exec_band_L9` | 2 | 5 | **10** | Any pgTAP failure; audit-log query returns a foreign `tenant_id` | Pre-filter on typed columns; `FORCE RLS`; claims-only tenant context | Disable `semantic-search` + RAG retrieval tenant-wide | Security Lead |
| R7 | AI & FinOps | Full-document chunking raises hallucination or token use | 3 | 3 | **9** | Golden-eval groundedness < 98%; tokens/run > 2× baseline | Tiered models; cited spans required; HITL band 0.45–0.74 | Revert to extract-only scoring for long CVs | FDE-B |
| R8 | User & Adoption | Head of AM/CS keeps the Friday CSV patching going | 3 | 3 | **9** | AM hours logged on Carbon > 5 h/month after Week 3 | Position the change as freeing AMs for expansion work (2.2 protocol); share the hours dashboard | — (process risk; escalate to SH-1) | FDE Lead |
| R9 | Commercial & Stakeholder | Silico CTO vetoes and builds in-house (webhook latency or pod isolation) | 2 | 4 | **8** | Webhook P95 > 400 ms in staging; any pod-boundary test failure | Signed webhook + DLQ; pod RLS tests shown to SH-7 at Saturday clinic | `ats.handoff_webhook` off → ERP polls `GET /evaluations` temporarily | FDE-B |
| R10 | User & Adoption | Guest reviewers bounce off magic links (expiry, spam filters) | 2 | 3 | **6** | Link-open rate < 70% within 24 h | 72 h expiry, resend action, branded sender domain | Fallback: internal reviewer forwards the redacted PDF packet | FDE-A |

**Critical (16–25):** R1 only, so its mitigation is built into the backlog (polling-only, v1 kept behind a flag).
**Watch list for the Week 4 renewal:** R2, R4 and R5, all tied to the Carbon contract.
