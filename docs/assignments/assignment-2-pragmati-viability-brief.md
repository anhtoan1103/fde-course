# Pragmati Viability Brief — TalentFlow AI-Native ATS (`FEAT-06` + `FEAT-07`)

**Assignment 2 · FDE Session 3 · Business Viability** · Author: ____________ · Due: Tue 11:59 PM

**Recommendation: FIX, do not kill — GA gated on the targets below; sequence Carbon Bank first.**
AI-ATS fails today on cost and reliability, not on demand. Every failing number traces to engineering defects (synchronous uncached LLM calls, a re-score on every UI filter, seat-gated reviewers, FKs to `hcm_positions`) that the FDE pilot can fix. At target state both accounts clear the 65% floor by 20+ points.

---

## 01 · 4-Gate Ledger

Monthly unit P&L per account (Revenue = ACV ÷ 12; Support & AM at $68/hr loaded; source: Session 3 worked arithmetic, data room 1.1/1.2):

| Line item | Silico now | Silico target | Carbon now | Carbon target |
|---|---:|---:|---:|---:|
| Revenue | $11,250 | $11,250 | $23,750 | $23,750 |
| Cloud infra | $1,280 | $890 | $2,450 | $1,920 |
| AI inference (≈1,420 / ≈950 runs) | $5,850 *($4.12/run)* | $105 *($0.074/run)* | $3,914 *($4.12/run)* | $70 *($0.074/run)* |
| Support & AM ops | $1,938 *(28.5 h)* | $480 *(7 h)* | $3,875 *(57 h)* | $950 *(14 h)* |
| **Gross margin** | **19.4%** | **86.9%** | **56.9%** | **87.6%** |

| Gate | Test | Now | Target | Evidence |
|---|---|:---:|:---:|---|
| **1 · Revenue Quality** | Defends GRR ≥90% or repeatable expansion, ≥80% shared core, LTV:CAC ≥3x | **PASS** | **PASS** | Carbon: $285K renewal in Strategic tier (94% GRR, 4.10x LTV:CAC); losing it → GRR 87.1%, −$980K cohort LTV. Silico: $135K net-new + $1.8M standalone pipeline. All 4 pilot requirements (position binding, approval routing, AI extraction, downstream handoff) map to **shared** `FEAT-07` ports/adapters — no vertical fork. |
| **2 · Full COGS** | Predictable AI spend (cache + quotas), cloud ≤12% rev, 0 h recurring patching | **FAIL** | **PASS** | AI = 52% (Silico) / 16% (Carbon) of revenue; no cache — 11.4 filter edits/req each re-run the full LLM pipeline. Cloud 11.4% / 10.3% (pass, barely). 28.5 h + 57 h/mo AM CSV glue. Target: AI <1% rev, cloud ~8%, AM hours cut 75% (residual = standard support, not patching). |
| **3 · Margin Floor @ peak** | Every tier ≥65% GM at peak load | **FAIL** | **PASS** | Friday peak runs cost $4.76 (+15.5%): Silico GM → **11.3%**, Carbon → **54.3%**. At target, peak AI adds <$20/mo — GM stays ~86.7% / ~87.5%. |
| **4 · Downside / SLA / Payback** | Uptime ≥99.9%, P95/P99 in budget, payback < 27-mo covenant | **FAIL** | **PASS** *(verify at Gate C)* | Uptime 99.42% → 15% SLA credit tier: Carbon −$3,563/mo (GM → 49.3%), Silico −$1,688/mo (GM → **5.2%**); 2× during payroll lock. P95 2,380 ms (budget 450), 504 rate 18.7% at peak. Carbon payback ($420K Strategic CAC): **31.1 mo** now ✗ → **20.2 mo** at target ✓. Silico: to hit the <14-mo standalone payback goal, CAC must be ≤$30.6K now vs ≤$136.9K at target. |

**Verdict:** Gate 1 passes today; Gates 2–4 fail on fixable engineering causes. Kill trigger: if the 14-day Gate C run (wk 8) does not hold ≤$0.08/eval, P95 ≤450 ms, ≥99.9% uptime and ≥65% GM, stop standalone sales and keep ATS as a suite-bundled feature only.

---

## 02 · Metric Tree — 4 leading metrics → P&L

| # | Leading (code & UX, per sprint) | Intermediate signal (weekly) | Lagging P&L KPI (quarterly) |
|---|---|---|---|
| **L1** | **Cache hit rate** on CV extraction/scoring: ~0% → **≥90%** (content-hash + tiered model routing) | AI cost/run **$4.12 → ≤$0.08**; AI spend $38.4K/mo → <$1K | **ATS GM 19.4% → 86.9%** (Silico); `CC-120` AI COGS avoids $0.92M 2027 run-rate |
| **L2** | **P95 latency** on `/ingest-evaluate`: **2,380 → ≤450 ms**; 504 rate 18.7% → <0.1% (async Redis queue) | Uptime **99.42% → ≥99.9%**; Silico JD-to-shortlist **5 days → <4 h** | **SLA credits** −15% of invoice → $0; Silico **$135K** conversion + **$1.8M** pipeline |
| **L3** | **Approval-flow completion**: multi-approver abandonment **61.8% → ≤18%**; reviewer 403s **71% → 0%** (DAG approvals + guest token) | Carbon Time-to-Offer **46 → ≤24 days**; FEAT-06 funnel 33% → 80%+ | **Carbon $285K renewal**; Strategic **GRR 94%** held (vs 87.1%) |
| **L4** | **Manual CSV / Excel reconciliation hours** per account: 57 h & 28.5 h → **≤14 h & ≤7 h** (self-serve flows, retire `.xlsm` tracker) | Unbilled AM hours **310+/mo → 0** patching; CSV reliance 64% → <15% | **Support & AM COGS** (`CC-130` $3.95M) ↓; **payback 31.1 → 20.2 mo**, inside 27-mo covenant |

```
L1 Cache hit ─────► AI $/run ──────────► Gross Margin %  ─┐
L2 P95 / 504s ────► Uptime, shortlist ──► SLA credits, Silico ARR ─┼─► CAC Payback & LTV
L3 Approval done ─► Time-to-Offer ──────► Carbon renewal, GRR ─────┤
L4 Manual hours ──► AM glue hours ──────► Support COGS, GM % ──────┘
```

---

## 03 · Impact Statements

**Carbon Bank** *(Thao Vu — sponsor; Hoang Le — security veto; Khanh Bui — operator)*
> By shipping in-app Branch + Risk Committee approval routing with tokenized guest-reviewer links (no extra HCM seats) and moving CV scoring onto an async, cached queue, we cut multi-approver abandonment from **61.8% to ≤18%** and reviewer 403s from **71% to 0**, compressing Time-to-Offer from **46 to ≤24 days**. This defends the **$285K renewal** (Strategic GRR 94% vs 87.1%; **$980K+** cohort LTV), lifts account GM from **56.9% to 87.6%** (+$7.3K gross profit/mo), and pulls CAC payback from **31.1 to 20.2 months** — inside the 27-month covenant — with Decree 13 / SBV controls (RLS on `pgvector`, PII masking) as a release gate.

**Silico** *(Mai Truong — sponsor; Jason Dang — technical veto)*
> By deploying content-hash caching (**≥90% hit**), tiered model routing and async batch ingest on a standalone core decoupled from `hcm_positions`, we cut AI cost per run from **$4.12 to ≤$0.08 (−98%)** and P95 from **2,380 to ≤450 ms**, compressing JD-to-shortlist from **5 days to <4 hours** for 180+ placements/quarter. This lifts Silico GM from **19.4% to 86.9%** (+$7.6K gross profit/mo), converts the **$135K standalone ACV** with sub-500 ms webhooks into Bench ERP, and makes the **$1.8M standalone pipeline** sellable above the 65% floor.

---

**Assumptions & open items.** (1) Cost target: data room cites $0.08 (FinOps, Gate C), $0.12 (feature catalog), $0.22 (OKR KR1.2); brief uses the strictest, $0.08. (2) Silico CAC is not in the data room; payback shown as a CAC ceiling. (3) L3 target ≤18% abandonment = current Mid-Market baseline (no target given). (4) Root cause of the Friday spike (DB IOPS vs. 251+ CV batches) must be confirmed from raw logs before committing capex. *Sources: Session 3 deck; data room 1.1, 1.2, 1.3, 1.4, 3.1, 4.1, 4.3a, 4.4a.*
