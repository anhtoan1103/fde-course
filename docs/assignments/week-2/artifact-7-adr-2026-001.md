# ADR-2026-001: Serve both pilots from one shared ATS core with per-client adapters

**Status:** PROPOSED · 29 Nov 2026 · **Authors:** ____________ (FDE Task Force, Shared Platform pod)
**Supersedes:** `ADR-2022-014`, `ADR-2025-008`, `ADR-2025-019` (on acceptance)
**Impacted:** `ats-workflow-service`, `rag-talent-matcher`, `pdf-resume-extractor`, `payroll-sftp-sync-daemon`, `pragmati-react-workbench` · stores `pragmati-core-pg15`, `pragmati-pgvector-store`, `pragmati-redis-broker` · SKUs `FEAT-06`, `FEAT-07`

---

## 1 · Context (forces, with numbers)

- **Two clients, two engineers, three weeks.** Silico must be live by the end of Week 3. Carbon Bank decides its **$285K** renewal at the end of Week 4, with a security hold already in place. Pragmati's mandate is one reusable product with no fork per client.
- **Standalone is impossible today.** `ats_requisitions.hcm_position_id` / `hcm_org_unit_id` / `reporting_manager_id` are `NOT NULL` FKs into HCM (`ADR-2022-014`). Silico's requisitions fail 100% (`SQLSTATE 23502`, `ats_requisitions_hcm_position_id_not_null`); AMs seeded **1,900 dummy HCM rows** that now leak into payroll validation.
- **Approvals can't express the bank.** A single `reporting_manager_id` cannot model Branch Manager + Risk Committee, so **64%** of Carbon requisitions run in `Carbon_Matrix_Hire_Tracker_v14.xlsm` (**61.8%** in-app abandonment, **46-day** Time-to-Offer vs 24 target). Packet links are seat-gated: **71%** of reviewer clicks get `403`.
- **AI path is synchronous and uncached** (`ADR-2025-019`): P95 **2,380 ms** / P99 **6,840 ms** (budget 450 / 1,200), **99.42%** uptime, **$4.12/run** ($38.4K/mo) vs **$0.08** target → standalone margin **19.4%** vs **65%** floor. Every filter change re-scores the batch (**11.4** re-runs per requisition). CVs are sliced at **4,096 chars**, so senior candidates score <45%.
- **Vectors have no isolation** (`ADR-2025-008`): tenant / pod / tier live in unindexed JSONB; RLS disabled; `exec_band_L9` and Silico client pods bleed across queries (open P1s from SH-4 and SH-7).
- **Disproved hypothesis:** the Friday 14:00–17:30 spike is *not* RDS IOPS from payroll previews. During the spike `pragmati-core-pg15` sits at **34% CPU / 28% IOPS**; the cause is **24 uvicorn worker slots** blocked on 5.5–9.2 s LLM calls (5.1 §4.1). Buying database capacity would not help.

## 2 · Options (same criteria)

| | A. Patch now, refactor later | B. Split team, one build per pilot | **C. Shared core, incremental** | D. Buy (HirePulse-style vendor matcher) |
|---|---|---|---|---|
| **Best case** | Fastest first fix: async + cache can be bolted onto `/ingest-evaluate` in days | Each engineer owns one deadline; a failure at one client is isolated | One fix for cost, latency and security serves both; new clients = new adapter | No matcher to build; vendor carries model cost |
| Meets Silico standalone (no HCM)? | ✗ still needs dummy rows | ✓ | ✓ | ✗ approvals/handoff still in our core |
| Meets Carbon approvals + payroll? | Partial (no approval model) | ✓ | ✓ | ✗ |
| Cost to ≤ $0.08/run? | ✓ | ✓ but built twice | ✓ once | Unknown: vendor pricing $35K–$90K ACV competes with our own SKU |
| Vertical fork / ARB "no forks" rule | Repeats `ADR-2022-014` shortcut | ✗ two codebases | ✓ | ✓ |
| Data residency (Decree 13) | ✓ | ✓ | ✓ | ✗ CV data leaves our VN VPC |
| Effort (2 engineers) | ~1.5 wk, debt remains | ~2 × 2 wk, merge later | ~2.5 wk incl. both adapters | Integration + procurement > 3 wk |

## 3 · Decision

**We will build one ATS domain core behind named ports, delivered incrementally: ports and the Silico path first, then one adapter per pilot. AI scoring moves to an async, cached, redacted pipeline with a hard cost cap.**

- **Core (client-agnostic):** requisition lifecycle, approval policy engine (N approvers, parallel or sequential, as configuration), scoring policy and confidence bands (no autonomous rejection), shortlist, and hire events.
- **Ports → adapters:**
  - `OrgAndBudgetValidationPort` → PeopleCore (Carbon) | tenant-local cost centre (Silico)
  - `ApprovalRoutingPolicyPort` → policy config per tenant
  - `ExternalPacketReviewPort` → scoped magic-link JWT
  - `PreHireHandoffPort` → SFTP payroll with lock guard (Carbon) | signed webhook (Silico)
  - `CandidateScoringPort` → redaction gateway + tiered LLM | BM25 fallback
  - `CandidateVectorPort` → pgvector with RLS
  - `EvalQueuePort` → Redis broker + SHA-256 cache

**How each legacy ADR is unwound:**

| Legacy ADR | Invariant removed | What we keep (its original intent) |
|---|---|---|
| `ADR-2022-014` | `NOT NULL` HCM FKs; single `approver_manager_id`; seat-gated packets; sync pre-hire trigger for all tenants | Payroll integrity for HCM tenants: `CHECK (tenant_mode = 'standalone' OR hcm_position_id IS NOT NULL)`; trigger kept for `hcm_coupled` only until the SFTP adapter is proven |
| `ADR-2025-008` | Scoping fields in unindexed JSONB; RLS disabled; Python post-filtering | Shared pgvector cluster (no new vector vendor capex) |
| `ADR-2025-019` | In-thread LLM calls; no cache; re-score on every filter; `[:4096]` slice | Same endpoints for the workbench; v1 path stays behind a flag until v2 is proven |

## 4 · FinOps, SLA and migration proof

**AI cost (Session 3 Gate 02 formula):** `AI_Burn = Runs × Cold_Run_Cost × (1 − Cache_Hit)`
- **Cache hit:** recruiters re-run a requisition 11.4× and mostly on unchanged CV×JD pairs, so the expected hit rate ≈ 1 − 1/11.4 ≈ **91%**. We target **≥ 90%**, keyed on `SHA-256(normalized_cv + jd_version)` with a 30-day TTL.
- **Cold run:** tiered routing (compact model for extraction, frontier model only for the top shortlist) caps a cold run at **≤ $0.60** (the 5.2a batch cap). Blended cost = $0.60 × 0.10 = **$0.06/run**, under the $0.08 target.
- **Silico:** ≈1,420 runs/mo × $0.06 ≈ **$85/mo** (vs $5,850). **Carbon:** ≈950 runs/mo × $0.06 ≈ **$57/mo** (vs $3,914). Margin lands at **~87%** for both, within $20 of the Session 3 targets (86.9% / 87.6%).

**SLA:** `POST …/evaluations` validates, enqueues and returns `202` in **< 180 ms**; control-plane P95 **≤ 450 ms**, P99 **≤ 1,200 ms**; workers handle **≥ 250 CVs / 60 s** with no 504s (k6 replay of 25- and 150-CV batches); LLM calls time out at 2,500 ms with no blind retries.

**Migration (expand → migrate → contract, no DDL in the 48–72 h payroll freeze, Mon–Wed release windows, Argo canary auto-abort at 5xx > 0.1%):**
1. **Expand:** make the HCM FK columns nullable with the `tenant_mode` CHECK; add `ats_approval_policies`, `ats_approval_steps`, `ats_review_tokens` and an outbox table `ats_hire_events`. Add typed `tenant_id`, `client_pod_id`, `confidentiality_tier` columns to `candidate_skill_chunks`, backfill from JSONB, index them, then `ENABLE` + `FORCE ROW LEVEL SECURITY`.
2. **Migrate:** route Silico to `standalone` (zero HCM rows); route Carbon approvals through the policy engine; dual-run the SFTP adapter against the legacy daemon in a dry-run for one payroll cycle.
3. **Contract:** delete the 1,900 dummy rows; retire `/approvals/reconcile-csv` for Carbon; stop reading the JSONB scope fields; remove the v1 `/ingest-evaluate` path.

**Kill switches (per tenant, rollback < 60 s):** `ats.v2_async_eval`, `ats.approval_policy`, `ats.guest_review`, `ats.handoff_webhook`, `ats.handoff_sftp`. Automatic trips: P99 > 1,200 ms for 5 min, daily AI spend > 120% of quota, LLM error > 5% in 60 s (each trips to BM25 fallback), or any RLS test failure (disables semantic search).

## 5 · Consequences

- **Gains:** cost, latency and isolation are fixed once for both clients; Silico runs with zero HCM rows; Carbon's approvals and reviewers move in-product (no `.xlsm`, no Friday CSV); the $1.8M standalone pipeline becomes sellable above the 65% floor; a future LLM or vendor change is an adapter swap.
- **Gave up:** a slower first pilot (the core is on the critical path and its estimate may slip from 1 to 2 weeks); an abstraction layer to maintain and police (no adapter imports into the core); live progress UI (polling only, SSE deferred); temporary dual paths (v1 + v2) during migration.

## 6 · Reversal trigger (any one reopens this ADR)

- The Silico standalone path is not creating requisitions with **0% 422s by day 7 of Week 2**. Then ship Silico's adapter on the partial core and move Carbon to Week 4 (never a fork).
- Blended AI cost stays **> $0.12/run for 2 consecutive weeks** after the cache ships.
- An adapter starts carrying domain logic (review finds client `if` branches in the core), or **only one pilot converts** at Week 4. Then re-evaluate whether the abstraction is worth keeping.

## 7 · Sign-off

| Role | Decision | Condition |
|---|---|---|
| SH-1 Minh-Anh Nguyen · VP Product | Approve | No per-client code in the core; Week 4 GA review |
| SH-2 Duc Tran · Principal Architect | Conditional | Expand-and-contract only; CI rejects new `ats_*` → `hcm_*` FKs; payroll dry-run passes before SFTP cut-over |
| FinOps / Controller | Conditional | Per-tenant daily token quota live before v2 serves traffic; alert at ≥ $0.10/run |
| Pragmati Security Lead (+ SH-4, SH-7 client gates) | Conditional | pgTAP RLS suite green; redaction gateway on every egress path; immutable audit log |
