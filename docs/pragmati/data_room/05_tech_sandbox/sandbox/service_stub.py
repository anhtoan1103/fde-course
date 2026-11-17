"""
Pragmati TalentFlow ATS - Runnable Sandbox Service Stub (Year 0 / 2026)
Run directly with Python 3 standard library: `python service_stub.py`

Simulates the legacy `/api/v1/ats/requisitions/ingest-evaluate` pipeline:
  1. CLUE-1: Hard NOT NULL FK check against `hcm_positions` / `hcm_org_units`.
  2. RH-2 Trap: Legacy `MAX_CHARS = 4096` PDF slice truncating multi-page senior CVs.
  3. CLUE-2: Synchronous uncached frontier LLM calls + naive 3x retry loop ($4.12/run, 6840ms P99).
  4. CLUE-3: Unfiltered vector search leaking `exec_band_L9` and cross-pod candidates.
"""
import hashlib
import json
import time
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

LEGACY_PDF_MAX_CHARS = 4096  # ADR-2025-019 bug blamed on VN tokenization (RH-2)
FRONTIER_COST_PER_CALL_USD = 0.068
MAX_NAIVE_RETRIES = 3

MOCK_PGVECTOR_CHUNKS = [
    {
        "chunk_id": "CHK-CB-EXEC-99",
        "text": "CONFIDENTIAL [exec_band_L9]: VP Treasury base VND 420M/mo + 35% SBV bonus.",
        "metadata_jsonb": {"tenant_id": "ten_carbon_bank", "confidentiality_tier": "exec_band_L9"},
    },
    {
        "chunk_id": "CHK-SIL-POD-A1",
        "text": "RING-FENCED: Principal Rust Architect locked exclusively to pod_us_stripe_clone.",
        "metadata_jsonb": {"tenant_id": "ten_silico_vn", "client_pod_id": "pod_us_stripe_clone"},
    },
]

@dataclass
class CandidatePayload:
    candidate_ext_id: str
    full_name: str
    raw_resume_text: str

@dataclass
class IngestRequest:
    tenant_id: str
    tenant_mode: str  # 'hcm_coupled' or 'standalone'
    caller_role: str
    caller_client_pod_id: Optional[str]
    requisition_code: str
    hcm_position_id: Optional[str]
    hcm_org_unit_id: Optional[str]
    jd_text: str
    candidates: List[CandidatePayload]

class LegacyTalentFlowService:
    def __init__(self) -> None:
        # Redis broker exists in infra, but cache dict is unused in legacy flow!
        self.redis_eval_cache: Dict[str, dict] = {}

    def validate_relational_constraints(self, req: IngestRequest) -> None:
        # TODO [FDE-HEXAGONAL-PORT]: Decouple Recruitment Domain from Core HCM NOT NULL FKs.
        # Introduce a RequisitionBudgetPort with a CoreHcmAdapter (Carbon Bank) and
        # StandaloneNoOpOrWebhookAdapter (Silico) so standalone calls stop failing with HTTP 422.
        if not req.hcm_position_id or not req.hcm_org_unit_id:
            raise ValueError(
                "HTTP 422 ForeignKeyViolation (ERR_FK_HCM_POSITION_NULL): "
                "ats_requisitions requires NOT NULL hcm_position_id and hcm_org_unit_id"
            )

    def retrieve_rag_context_unfiltered(self, req: IngestRequest) -> List[str]:
        # TODO [FDE-VECTOR-RLS]: Enforce pre-retrieval SQL/RLS filtering on promoted columns
        # (tenant_id, confidentiality_tier, client_pod_id) BEFORE cosine similarity search.
        return [c["text"] for c in MOCK_PGVECTOR_CHUNKS]

    def extract_pdf_resume(self, raw_text: str) -> str:
        # TODO [FDE-DOC-CHUNKER]: Remove hard-coded 4,096-char slice (RH-2 root cause) and
        # implement section-aware multi-page chunking so Page 2+ senior history is preserved.
        return raw_text[:LEGACY_PDF_MAX_CHARS]

    def score_candidate_sync_uncached(self, jd_text: str, sliced_cv: str, rag_ctx: List[str]) -> dict:
        # TODO [FDE-ASYNC-FINOPS]:
        # 1. Offload batch evaluation to `pragmati-redis-broker` async worker queue (HTTP 202).
        # 2. Cache by SHA-256(jd_version_hash + cv_content_hash) to stop re-billing unchanged CVs.
        # 3. Replace naive 3x frontier LLM retries with tiered small-model routing + circuit breaker.
        incurred_cost = 0.0
        simulated_latency_ms = 0
        for attempt in range(1, MAX_NAIVE_RETRIES):
            time.sleep(0.015)  # Scaled down 10x so local sandbox script finishes quickly
            simulated_latency_ms += 145
            incurred_cost += FRONTIER_COST_PER_CALL_USD
            if attempt == 2:
                break
        has_senior_golang = "Senior Golang" in sliced_cv
        return {
            "match_score": 0.86 if has_senior_golang else 0.41,
            "truncated_at_4096": len(sliced_cv) == LEGACY_PDF_MAX_CHARS,
            "leaked_rag_snippets": len(rag_ctx),
            "cost_usd": round(incurred_cost, 4),
            "latency_ms": simulated_latency_ms,
        }

    def ingest_and_evaluate(self, req: IngestRequest) -> dict:
        self.validate_relational_constraints(req)
        rag_ctx = self.retrieve_rag_context_unfiltered(req)
        total_cost = 0.0
        total_latency_ms = 35
        results = []
        for cand in req.candidates:
            sliced = self.extract_pdf_resume(cand.raw_resume_text)
            scored = self.score_candidate_sync_uncached(req.jd_text, sliced, rag_ctx)
            total_cost += scored["cost_usd"]
            total_latency_ms += scored["latency_ms"]
            results.append({"candidate_ext_id": cand.candidate_ext_id, **scored})
        status = 504 if total_latency_ms > 6000 else 200
        return {
            "http_status": status,
            "endpoint": "/api/v1/ats/requisitions/ingest-evaluate",
            "cv_batch_size": len(req.candidates),
            "simulated_p99_latency_ms": total_latency_ms,
            "total_ai_cost_usd": round(total_cost, 2),
            "cache_hits": 0,
            "sample_result": results[0] if results else None,
        }

if __name__ == "__main__":
    svc = LegacyTalentFlowService()
    print("=== TEST 1: Silico Standalone Request (No Dummy HCM FKs) ===")
    try:
        svc.ingest_and_evaluate(IngestRequest(
            tenant_id="ten_silico_vn", tenant_mode="standalone", caller_role="recruiter",
            caller_client_pod_id="pod_eu_insurtech", requisition_code="REQ-SIL-311",
            hcm_position_id=None, hcm_org_unit_id=None, jd_text="Senior Golang Engineer",
            candidates=[],
        ))
    except ValueError as exc:
        print("Caught Expected Failure:", exc)

    print("\n=== TEST 2: 30-CV Batch with AM Dummy FK + Multi-Page Senior CV ===")
    page1_padding = "Bilingual VN/EN Cover Summary & Early Internships. " * 90  # >4,500 chars
    multi_page_cv = page1_padding + " [PAGE 2] 2020-2026 Senior Golang Distributed Architect"
    batch = [
        CandidatePayload(f"CAND-{i:02d}", f"Engineer {i}", multi_page_cv)
        for i in range(1, 31)
    ]
    out = svc.ingest_and_evaluate(IngestRequest(
        tenant_id="ten_silico_vn", tenant_mode="standalone", caller_role="recruiter",
        caller_client_pod_id="pod_eu_insurtech", requisition_code="REQ-SIL-311",
        hcm_position_id="POS-SIL-FAKE01", hcm_org_unit_id="ORG-SIL-DUMMY",
        jd_text="Need Senior Golang Distributed Architect", candidates=batch,
    ))
    print(json.dumps(out, indent=2))
