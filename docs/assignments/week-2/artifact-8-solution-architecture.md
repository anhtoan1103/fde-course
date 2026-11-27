# Artifact 8 · Proposed Solution Architecture — One AI-ATS Core, Two Pilots

**Pattern:** Ports & Adapters (hexagonal) + async AI pipeline · **Decision record:** ADR-2026-001 · **Author:** ____________

## 1 · Blueprint

```
 INBOUND ADAPTERS                     SHARED ATS DOMAIN CORE                      OUTBOUND PORTS → ADAPTERS
 (driving)                            (no client code, no HCM/SFTP/LLM types)     (driven)

 Recruiter Workbench (React) ─┐                                                   OrgAndBudgetValidationPort
 Standalone REST API v2      ─┼─► [Tenant context: JWT → tenant_id, pod]           ├─ PeopleCore adapter ........ Carbon
   (Silico ERP / API users)   │          │                                         ├─ Tenant cost-centre adapter  Silico
 Guest Review (magic-link JWT)┘          ▼                                         └─ Mock adapter ............. demo/tests
                                ┌──────────────────────────────┐                 ApprovalRoutingPolicyPort
                                │ Requisition lifecycle        │                   └─ Policy-config adapter (per tenant)
                                │ Approval policy engine       │                 ExternalPacketReviewPort
                                │   (N approvers, ∥ or →)      │                   └─ Magic-link JWT + PII-redacted view
                                │ Scoring policy + confidence  │                 PreHireHandoffPort (hire events, outbox)
                                │   bands (no auto-reject)     │                   ├─ SFTP payroll + lock guard  Carbon
                                │ Shortlist · Hire events      │                   ├─ Signed webhook (<500 ms)   Silico
                                └──────────────┬───────────────┘                   └─ Mock ERP / SFTP receiver
                                               │ enqueue                         CandidateScoringPort (LLM)
                                               ▼                                   ├─ Redaction gateway → tiered LLM
                              EvalQueuePort: Redis broker + SHA-256 cache          ├─ BM25 fallback (circuit breaker)
                              (202 + workflow_run_id in <180 ms; workers           └─ Mock LLM (golden-eval fixtures)
                               process ≥250 CVs/60 s; full multi-page chunking)  CandidateVectorPort
                                                                                   └─ pgvector + RLS pre-filter
                                                                                 AuditLogPort
                                                                                   └─ append-only security_audit_log
```

**Per-tenant configuration only, never code:**
- **Carbon Bank** = `tenant_mode=hcm_coupled` + PeopleCore + SFTP + a 2-step parallel policy (Branch Manager ∥ Risk Committee).
- **Silico** = `tenant_mode=standalone` + cost-centre + webhook + a 2-step sequential policy (Delivery Lead → client pod reviewer) + `client_pod_id` scoping.

## 2 · Where the three controls live

| Control | Where | How |
|---|---|---|
| **Tenant & pod isolation** | Inbound adapters → every DB session | Tenant, mode and pod are read from **JWT claims, never the request body**. Each session sets `app.current_tenant_id` / `app.client_pod_id`. PostgreSQL `FORCE ROW LEVEL SECURITY` applies on `ats_*` and `candidate_skill_chunks`. Vector queries **pre-filter** on typed `tenant_id`, `client_pod_id`, `confidentiality_tier` before the cosine scan. `exec_band_L9` requires the `hr_exec_comp_authorized` claim. |
| **Personal-data redaction** | `CandidateScoringPort`, before *any* egress or embedding | A regex + NER scrubber removes CCCD/CMND, tax ID, passport, bank account, phone, email, address, DOB, marital status and religion, and strips health/PHI appendices. Resume text is wrapped as untrusted input with JSON-schema output. Guest packets are served from a redacted projection. Every retrieval and score writes to `security_audit_log`. |
| **Payroll freeze (48–72 h)** | SFTP adapter on `PreHireHandoffPort` + deploy pipeline | If `is_payroll_locked = true`, hire events stay in the outbox holding queue (idempotent) and are released after the freeze. Nothing writes live `hcm_employees`. Argo Rollouts + the PagerDuty calendar block deploys during the freeze. |

## 3 · API assumptions (every call)

**Common to all inbound calls:**
- `Authorization: Bearer <JWT>` carrying `sub`, `tenant_id`, `tenant_mode`, `client_pod_id?` and `roles[]`.
- `X-Tenant-ID` must equal the JWT claim (otherwise 403).
- `Idempotency-Key` on every POST.
- Errors use the existing `ErrorEnvelope {error_code, message, trace_id}`.

New contract is versioned **`/api/v2`**; v1 remains behind a flag during migration (assumption to confirm with SH-2).

| # | Call | Request (key fields) | Response | Errors / notes |
|---|---|---|---|---|
| 1 | `POST /api/v2/ats/requisitions` | `requisition_code`, `job_title`, `jd_text`, `org_ref {hcm_position_id?, cost_center_code?}`, `approval_policy_id` | `201 {requisition_id, approval_status, steps[]}` | `400 ERR_ORG_REF_INVALID` (typed; never an FK 422) · `409 ERR_PAYROLL_LOCKED` (hcm_coupled only) |
| 2 | `POST /api/v2/ats/requisitions/{id}/evaluations` | `candidates[] (≤150) {candidate_ext_id, resume_file_ref}` , `jd_version` | `202 {workflow_run_id, status_url}` in <180 ms | `429 ERR_TOKEN_QUOTA` · no LLM call in the request thread |
| 3 | `GET /api/v2/ats/evaluations/{workflow_run_id}` | — (poll every 2–5 s) | `200 {status, progress_pct, results[] {candidate_ext_id, match_score, confidence_band, cited_spans[], cache_hit}, ai_cost_usd, fallback_active}` | `404` if run belongs to another tenant (RLS) |
| 4 | `POST /api/v2/ats/requisitions/{id}/approvals/{step_id}/decision` | `decision` (approve / reject), `comment` | `200 {approval_status, remaining_steps[]}` | `403` if caller is not that step's approver |
| 5 | `POST /api/v2/ats/shortlists/{id}/review-links` | `reviewer_email`, `view` (redacted / internal), `expires_in_hours ≤ 72` | `201 {review_url, expires_at}` (single-use JWT, `aud=packet:{id}`) | No `hcm_employees` seat needed |
| 6 | `GET /api/v2/ats/shortlists/{id}/packet` | Guest JWT from link | `200 {shortlist_id, candidates[] (redacted for external)}` | `401` expired · `403` wrong pod |
| 7 | `POST /api/v2/ats/candidates/semantic-search` | `query_text`, `top_k ≤ 25` (tenant/pod from claims) | `200 {chunks[] {chunk_id, similarity_score, chunk_text}}` | RLS pre-filter; no `unindexed_metadata` returned |
| 8 | **Outbound → Silico ERP** `POST {silico_webhook_url}` | Events `shortlist.approved`, `offer.accepted`: `{event_id, type, occurred_at, tenant_id, client_pod_id, requisition_code, candidate_ext_id}` | Expect `2xx` within 500 ms | Headers `X-Pragmati-Signature` (HMAC-SHA256), `X-Event-ID`, `X-Timestamp`; retry with exponential backoff → dead-letter queue; receiver dedupes on `event_id` |
| 9 | **Outbound → Carbon payroll SFTP** | Fixed-width hire batch (`employee_ref`, `position_id`, `budget_ledger_id`, `start_date`), 02:00 ICT nightly | SFTP ack file | Paused during the payroll lock; released from the holding queue afterwards |
| 10 | **Outbound → LLM provider** (via redaction gateway) | Redacted chunks + rubric, JSON-schema output | Structured score + cited spans | 2,500 ms timeout, 0 blind retries; breaker → BM25 at > 5% errors / 60 s or quota hit |

## 4 · Mock services (for Saturday's clinic and tests)

Mock adapters plug into the same ports:
- **Mock org adapter** with Carbon seed positions
- **Mock ERP receiver** that verifies the HMAC signature and echoes latency
- **Mock SFTP drop** with a lock-window toggle
- **Mock LLM** replaying the 30-case golden eval set

This lets both pilots demo end to end before Carbon's HCM or Silico's ERP is reachable.
