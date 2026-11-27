# Artifact 9 · 3-Week Prioritized ATS Backlog (supersedes Artifact 5)

**Team capacity:** 2 engineers × 5 days × 3 weeks = **30 eng-days**. **Planned:** 26 eng-days (~15% buffer for the core-estimate slip).
**Priority logic:** P0 blockers first (decoupling, RLS, cache, guest links), then DVF score (Artifact 6). **Deadlines:** Silico live **end of Week 3** · Carbon renewal **end of Week 4**.

## Week 2 (W+1) · Foundation — P0 core blockers

**Exit gate: API & Contract Sign-Off** (SH-2 architecture, SH-7 API contract)

| ID | Item | Track | DVF | Size (eng-days) | Depends on |
|---|---|---|:-:|:-:|---|
| B1 | Ports + `/api/v2` OpenAPI contract + mock adapters (org, ERP, SFTP, LLM) | Shared Core | F1/F7 | 2 | — |
| B2 | Expand migration: nullable HCM FKs + `tenant_mode` CHECK; `OrgAndBudgetValidationPort` (PeopleCore + cost-centre adapters) | Shared Core | F1 · 4.60 | 2 | B1 |
| B3 | Vector isolation: typed tenant/pod/tier columns, backfill, `FORCE RLS`, pgTAP suite | Shared Core | F3 · 4.10 | 2 | — |
| B4 | Async eval: Redis queue, `202` + job ID, SHA-256 cache, polling endpoint | Shared Core | F2 · 3.95 | 3 | B1 |
| | **Week total** | | | **9** | |

**Exit evidence:**
- Silico creates a requisition with **0% 422s** and zero HCM rows.
- pgTAP RLS suite is green.
- An evaluation returns `202` in **<180 ms**.
- The v2 contract is signed off.

## Week 3 (W+2) · Adapters — dual-client flows

**Exit gate: HR & Candidate UAT** (SH-5/SH-6 Carbon, SH-8 Silico) · **Silico go-live**

| ID | Item | Track | DVF | Size (eng-days) | Depends on |
|---|---|---|:-:|:-:|---|
| B5 | Silico signed-webhook adapter + outbox + dead-letter queue (`shortlist.approved`, `offer.accepted`) | Silico | F7 · 4.40 | 1.5 | B1 |
| B6 | Guest review magic links + redacted packet view | Shared Core | F6 · 4.25 | 2 | B1 |
| B7 | Approval policy engine (N approvers, parallel/sequential) + Carbon & Silico policy config | Shared Core | F5 · 4.20 | 3 | B2 |
| B8 | PII redaction gateway + tiered model routing + full multi-page chunking | Shared Core | F4/F9 | 2 | B4 |
| B9 | Per-tenant feature flags & kill switches (5 flags) | Shared Core | F11 · 3.90 | 0.5 | — |
| | **Week total** | | | **9** | |

**Exit evidence:**
- Silico webhook P95 **<500 ms** with signature verified by SH-7.
- Reviewer 403 rate is **0%**.
- Carbon runs one requisition through both approvers in-app.
- Silico is live behind a flag.

## Week 4 (W+3) · Harden — showcase ready

**Exit gate: Deployment Endorsement** (SH-1, FinOps, Security + SH-4) · **Carbon renewal decision**

| ID | Item | Track | DVF | Size (eng-days) | Depends on |
|---|---|---|:-:|:-:|---|
| B10 | Carbon SFTP handoff adapter with payroll-lock guard; one-cycle dry run vs legacy daemon | Carbon Bank | F8 · 3.60 | 2 | B7 |
| B11 | FinOps circuit breaker: per-tenant token quota + BM25 fallback | Shared Core | F10 · 3.85 | 1.5 | B4 |
| B12 | Per-tenant telemetry: cost/run, cache hit, P95/P99, 403/422 rates | Shared Core | F18 · 3.50 | 1 | B4 |
| B13 | Guardrail proof: 30-case golden eval (≥98% groundedness) + k6 25/150-CV replay | Shared Core | — | 1.5 | B8 |
| B14 | Contract step + "Aha!" demo flow: delete 1,900 dummy rows, retire Carbon's CSV reconcile, scripted end-to-end demo | Shared / Both | — | 2 | B5–B10 |
| | **Week total** | | | **8** | |

**Exit evidence:**
- 7-day run at P95 ≤ 450 ms, ≤ $0.08/run, cache hit ≥ 90%.
- SFTP dry run has zero defects.
- Carbon Time-to-Offer trend is tracked from in-app data.

## If the core slips from 1 to 2 weeks (Session 4 scenario)

Silico's deadline comes first:
- **Protect:** B2, B4, B5.
- **Move to Week 4:** B7 (Carbon approvals). The payroll path is never at risk, because Carbon stays on the legacy SFTP daemon until B10's dry run passes.
- **Ship as minimum in Week 4:** B11 is reduced to the hard token quota only; the BM25 fallback slips after Week 4.

## Out of scope (from Artifact 6)

| Item | Verdict | Reason |
|---|---|---|
| Live SSE progress UI | DEFER | Polling is sufficient for the pilot |
| `FEAT-04` migration scripts | DEFER | v1 end of life is Q2 2027 |
| Bilingual fine-tuning | CUT | Truncation is the root cause, fixed by B8 |
| Self-hosted LLM | CUT | Becomes an adapter swap behind the LLM port later |
| Silico rate-card CRM | CUT | Excluded by Annex B |
| Carbon SBV credit-check engine | CUT | Excluded by Annex B |
