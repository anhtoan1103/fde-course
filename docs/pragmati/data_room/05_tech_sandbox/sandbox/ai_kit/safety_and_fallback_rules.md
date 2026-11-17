# Pragmati TalentFlow AI Safety, Compliance & Deterministic Fallback Specification
**Document ID:** `GOV-AI-SAFE-2026-5.5` | **Applies To:** `ats-workflow-service`, `rag-talent-matcher`, `pragmati-pgvector-store`
**Commercial & Regulatory Baseline:** >=65.0% Gross Margin Floor | <=$0.08/eval Budget | Vietnam Decree 13 (PDPA) & SBV Circular 09

---

## 1. Latency SLAs & Asynchronous Queue Offloading
* **API Control-Plane Latency Caps:**
  * **P95 Budget:** `<= 450ms` (Year 0 baseline violation: `2,380ms`)
  * **P99 Budget:** `<= 1,200ms` (Year 0 baseline violation: `6,840ms`)
* **Mandatory Async Decoupling:** `/api/v1/ats/requisitions/ingest-evaluate` MUST NOT invoke external LLM or embedding endpoints inside the synchronous FastAPI uvicorn request thread. Batches `> 1` CV must validate schema/ports, enqueue a job onto `pragmati-redis-broker`, and return `HTTP 202 Accepted` with a pollable/SSE `workflow_run_id` in `< 180ms`.
* **Per-Call Timeout:** Individual outbound LLM worker calls enforce a hard `2,500ms` socket timeout with `0` blind frontier-model retries.

---

## 2. Vector Isolation, RBAC & Multi-Tenant Security (Remediation for CLUE-3)
* **Zero Prompt-Only Access Control:** Prompt instructions (`"please try not to mention exec_band_L9"`) are strictly prohibited as a security boundary.
* **Database-Enforced Pre-Filtering:** `candidate_skill_chunks` MUST promote `tenant_id UUID NOT NULL`, `confidentiality_tier VARCHAR(32) NOT NULL`, `client_pod_id VARCHAR(64)`, and `policy_effective_to DATE` to first-class indexed columns with **PostgreSQL Row-Level Security (`ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY`)** bound to `current_setting('app.current_tenant_id')`.
* **Rank & Pod Gates:**
  * Carbon Bank callers lacking `hr_exec_comp_authorized` claim are hard-blocked in SQL (`WHERE confidentiality_tier != 'exec_band_L9'`) prior to vector cosine scan.
  * Silico callers with a pod scope enforce `WHERE client_pod_id = current_setting('app.client_pod_id') OR exclusivity_lock = FALSE`.

---

## 3. PII / PHI Redaction & Regulatory Egress Controls (Decree 13 / SBV / GDPR)
* **Mandatory Pre-LLM Redaction Gateway:** Before any text leaves Pragmati's Vietnam VPC (`vn-hcm-1`) to an LLM API or enters `pragmati-pgvector-store`, deterministic regex + NER scrubbers MUST replace:
  * Vietnam 12-digit Citizen ID (`CCCD` / `CMND`), Tax ID (`MST`), Passport numbers, and Bank Account numbers.
  * Direct personal contact markers (`phone`, `email`, `street_address`) and protected demographic fields (`date_of_birth`, `marital_status`, `religion`).
  * Attached clinical/health checkup records (`PHI` / hospital lab appendices) — stripped completely and never indexed.
* **Immutable Audit Trail:** Every RAG retrieval, score generation, and external shortlist view writes an append-only row to `security_audit_log` capturing `tenant_id`, `actor_id`, `chunk_ids_accessed`, `prompt_hash`, and `model_version`.

---

## 4. Hallucination Ceilings, Prompt-Injection Sandboxing & HITL Routing
* **Hallucination Ceiling:** Groundedness pass rate on the 30-case Golden Eval Suite MUST achieve `>= 98.0%` (`<= 2.0%` unsupported claim rate) before production deployment.
* **Untrusted Input Sandboxing:** Candidate resume text (`raw_resume_text`) is untrusted external input. It MUST be wrapped in strict non-executable delimiters, stripped of hidden/zero-point PDF text layers, and validated via strict JSON Schema structured outputs.
* **Confidence Routing & Prohibition on Autonomous Rejection (AEDT Guardrail):**
  * `0.75 – 1.00` (`HIGH_AUTO_SHORTLIST`): Surfaced in "Recommended Shortlist" tab with cited resume spans; human recruiter still approves external sharing.
  * `0.45 – 0.74` (`MEDIUM_HITL_REVIEW`): Routed to mandatory Human-in-the-Loop review queue; UI highlights missing vs. matched competencies.
  * `0.00 – 0.44` (`LOW_MANUAL_TRIAGE`): Placed in manual triage bucket. **Autonomous candidate rejection emails or automated disposition transitions without explicit human click sign-off are strictly forbidden.**

---

## 5. FinOps Token Budgets & Deterministic Circuit-Breaker Fallbacks
* **Unit Cost Guardrail:** Target `<= $0.08` per candidate evaluation run (restoring `>= 65.0%` standalone/custom gross margin floor).
  1. **Content-Hash Deduplication:** Compute `SHA-256(normalized_jd_hash + normalized_cv_hash)` in `pragmati-redis-broker` (TTL 30 days). Unchanged CVs on minor JD edits return cached structured scores at `$0.00` LLM cost.
  2. **Tiered Model Routing:** Use compact extraction models for structured skill/tenure parsing after full multi-page chunking (removing the legacy `4,096`-char slice); invoke frontier synthesis only on top-shortlisted candidates.
* **Deterministic Circuit Breaker:** If external LLM error rate exceeds `5%` over a 60-second window, P95 worker latency exceeds `2,200ms`, or a tenant exceeds its daily FinOps token quota:
  * Trip circuit breaker to `OPEN` state.
  * Fallback immediately to **Deterministic BM25 + Structured Skill-Taxonomy Keyword Scorer** inside PostgreSQL `tsvector`.
  * Stamp UI badge `DETERMINISTIC_FALLBACK_ACTIVE — PENDING_HITL_VERIFICATION` so Carbon Bank and Silico recruiters continue screening with zero HTTP 504 outages.
