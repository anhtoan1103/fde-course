# Artifact 6 · Combined DVF Scoreboard — Pragmati AI-ATS (`FEAT-06` + `FEAT-07`)

**Audience:** Business stakeholders (SH-1 Product, CFO/FinOps, SH-5 Thao Vu, SH-8 Mai Truong) · **Stage:** Pre-Build (Week 2 of 4) · **Author:** ____________

## 1 · Pillar weights (sum = 100%)

| Pillar | Weight | Why this weight at this stage |
|---|:---:|---|
| **Desirability** | **25%** | Demand is already evidenced (Week 1): 61.8% approval abandonment, 46-day Time-to-Offer, 5-day shortlist, 403s on 71% of reviewer clicks, 33% funnel completion. Lower weight because it is no longer the open question. |
| **Viability** | **35%** | Deal Desk has a hard hold on GA: ATS margin 19.4% vs 65% floor; $420K pilot ACV at risk (Carbon $285K renewal + Silico $135K). |
| **Feasibility** | **40%** | The binding constraint: 2 engineers × 3 weeks, Silico live end of W3, Carbon renewal end of W4 with a security hold, and two hard vetoes (SH-2 schema, SH-4/SH-7 security). |

**Scoring (1–5):** 5 = strong evidence / unblocks revenue / ≤2 eng-days with low risk · 3 = partial evidence / indirect / 3–4 days or moderate risk · 1 = no evidence / no revenue link / >1 week or high risk.
**Verdict rule:** weighted ≥ 3.50 → **GO** · 2.50–3.49 → **DEFER** · < 2.50 → **CUT**. **Override:** anything excluded by Pilot SOW Annex B, or client-specific logic in the core (a vertical fork), is **CUT** regardless of score.

## 2 · Initiative-level score

| Scope | D | V | F | Weighted | Verdict |
|---|:---:|:---:|:---:|:---:|:---:|
| Carbon Bank pilot (HCM-integrated) | 5 | 5 | 3 | **4.20** | GO |
| Silico pilot (standalone) | 4 | 4 | 3 | **3.60** | GO |
| **Unified AI-ATS (one core, both pilots)** | 4 | 4 | 3 | **3.60** | **GO — conditional on F1–F3 landing in Week 2** |

## 3 · Capability scoreboard

| ID | Capability | Track | D | V | F | Score | Verdict | Evidence (data room / Session 3) |
|---|---|---|:-:|:-:|:-:|:-:|:-:|---|
| F1 | Decouple ATS from HCM FKs (`OrgAndBudgetValidationPort`) | Shared Core | 5 | 5 | 4 | **4.60** | GO | Silico 100% `HTTP 422`; 1,900 dummy HCM rows (5.1 §3.1); unblocks $135K + $1.8M pipeline |
| F7 | Signed webhook to Silico Bench ERP (`PreHireHandoffPort`) | Silico | 4 | 4 | 5 | **4.40** | GO | <500 ms webhook is SH-7's hard requirement (2.2) |
| F6 | Tokenized guest reviewer links (`ExternalPacketReviewPort`) | Shared Core | 5 | 4 | 4 | **4.25** | GO | 403 on 71% of reviewer clicks (4.3a §4); no extra HCM seats |
| F5 | Configurable approval policy, N approvers (`ApprovalRoutingPolicyPort`) | Shared Core | 5 | 5 | 3 | **4.20** | GO | 61.8% abandonment; `.xlsm` tracker; 57 h/mo AM glue at Carbon |
| F3 | `pgvector` RLS + typed tenant / pod / tier columns | Shared Core | 3 | 5 | 4 | **4.10** | GO | Open P1 security tickets veto $420K (4.3b); CI RLS check failing (5.3) |
| F2 | Async eval queue (202 + job ID) + content-hash cache + tiered models | Shared Core | 4 | 5 | 3 | **3.95** | GO | $4.12 → ≤$0.08/run; GM 19.4% → 86.9% (Session 3); P95 2,380 ms |
| F11 | Per-tenant feature flags & kill switches | Shared Core | 2 | 4 | 5 | **3.90** | GO | <60 s rollback required (5.2a §2.7) |
| F10 | FinOps circuit breaker, token quota, BM25 fallback | Shared Core | 2 | 5 | 4 | **3.85** | GO | Uncapped spend $38.4K/mo vs $6.5K beta cap (1.1 §3.4) |
| F4 | PII redaction gateway before LLM & embeddings | Shared Core | 3 | 4 | 4 | **3.75** | GO | Decree 13 / SBV; Carbon security hold (5.5 §3) |
| F9 | Full multi-page CV chunking (remove 4,096-char slice) | Shared Core | 4 | 3 | 4 | **3.65** | GO | Senior CVs score <45%; 25% of tenants churn at shortlist (4.3a §4) |
| F8 | SFTP payroll handoff adapter with lock-window guard | Carbon Bank | 4 | 4 | 3 | **3.60** | GO (staged) | Zero re-keying errors (SH-5); 2 missed lock windows = termination for cause (1.2 §4) |
| F18 | Per-tenant telemetry: cost/run, cache hit, P95, 403/422 rate | Shared Core | 2 | 4 | 4 | **3.50** | GO | Needed to prove Week 4 deployment gate |
| F12 | Live async progress in UI (SSE / WebSocket) | Shared Core | 3 | 2 | 3 | **2.65** | DEFER | Polling is enough for pilot; full async UI was sized at 5.5 eng-weeks (ADR-2025-019) |
| F13 | `FEAT-04` v1 → `FEAT-06` migration scripts | Out-of-Scope | 3 | 3 | 2 | **2.60** | DEFER | v1 EOL Q2 2027 (3.1 §6) — after pilots |
| F15 | Custom bilingual embedding fine-tuning | Out-of-Scope | 3 | 2 | 2 | **2.25** | CUT | Raw-payload mandate: truncation is the root cause, fixed by F9 (4.1) |
| F14 | Self-hosted quantized LLM on GPU | Out-of-Scope | 1 | 3 | 1 | **1.70** | CUT | Capex; becomes an adapter swap behind the LLM port later |
| F16 | Silico client-billing rate-card CRM | Out-of-Scope | 3 | 1 | 2 | 1.90 | **CUT (Annex B)** | Excluded by Silico pilot SOW (1.2 §2) |
| F17 | Carbon SBV credit / background-check engine | Out-of-Scope | 3 | 2 | 1 | 1.85 | **CUT (Annex B)** | Excluded by Carbon pilot SOW (1.2 §2) |

## 4 · Viability check at target scope (Session 3 unit P&L)

| Account | Monthly revenue | COGS now → target | Gross margin now → target | Payback |
|---|---:|---:|---:|---|
| Silico | $11,250 | $9,068 → $1,475 | **19.4% → 86.9%** | standalone goal <14 mo needs CAC ≤ $136.9K at target |
| Carbon Bank | $23,750 | $10,239 → $2,940 | **56.9% → 87.6%** | 31.1 → 20.2 mo (covenant 27 mo) |

**Bottom line for the business:** 12 capabilities GO, 2 DEFER, 4 CUT. Every GO item is shared-core or a thin adapter, so there is no vertical fork. The GO set is what moves both accounts above the 65% floor and lifts the Deal Desk hold.
