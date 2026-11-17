-- ============================================================================
-- PRAGMATI YEAR 0 (2026) SANDBOX DDL & GROUND-TRUTH SEED DATA
-- Target Stores:
--   1. pragmati-core-pg15 (PostgreSQL 15 Primary Relational Store)
--   2. pragmati-pgvector-store (Shared PostgreSQL Cluster with pgvector)
--   Note: pragmati-redis-broker (Redis 7) is provisioned in infra but UNUSED by
--   rag-talent-matcher content-hash caching due to ADR-2025-019.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Core HCM Master Tables (pragmati-core-pg15)
CREATE TABLE hcm_org_units (
    org_unit_id VARCHAR(32) PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    org_name VARCHAR(128) NOT NULL,
    is_phantom_am_workaround BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE hcm_positions (
    position_id VARCHAR(32) PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    org_unit_id VARCHAR(32) NOT NULL REFERENCES hcm_org_units(org_unit_id),
    budget_ledger_id VARCHAR(64) NOT NULL,
    confidentiality_tier VARCHAR(32) NOT NULL DEFAULT 'standard'
);

CREATE TABLE hcm_employees (
    employee_id VARCHAR(32) PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    email VARCHAR(128) NOT NULL,
    role_title VARCHAR(128) NOT NULL,
    is_active_paid_seat BOOLEAN NOT NULL DEFAULT TRUE,
    is_dummy_standalone_seed BOOLEAN NOT NULL DEFAULT FALSE
);

-- 2. Legacy Coupled ATS Tables (CLUE-1 & CLUE-4)
-- Notice hard NOT NULL FKs to hcm_positions and hcm_org_units (ADR-2022-014)
-- and single linear reporting_manager_id incapable of dual matrix sign-offs.
CREATE TABLE ats_requisitions (
    requisition_id VARCHAR(32) PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    tenant_mode VARCHAR(24) NOT NULL CHECK (tenant_mode IN ('hcm_coupled', 'standalone')),
    requisition_code VARCHAR(48) NOT NULL,
    hcm_position_id VARCHAR(32) NOT NULL REFERENCES hcm_positions(position_id),
    hcm_org_unit_id VARCHAR(32) NOT NULL REFERENCES hcm_org_units(org_unit_id),
    reporting_manager_id VARCHAR(32) NOT NULL REFERENCES hcm_employees(employee_id),
    job_title VARCHAR(160) NOT NULL,
    approval_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_LINEAR_MGR',
    shadow_reconciled_from VARCHAR(128),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE ats_workflow_runs (
    workflow_run_id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    endpoint_path VARCHAR(128) NOT NULL,
    requisition_id VARCHAR(32),
    cv_batch_size INT NOT NULL,
    http_status INT NOT NULL,
    latency_ms INT NOT NULL,
    ai_cost_usd NUMERIC(8,2) NOT NULL,
    redis_cache_hits INT NOT NULL DEFAULT 0,
    rds_cpu_util_pct NUMERIC(5,2) NOT NULL,
    rds_iops_util_pct NUMERIC(5,2) NOT NULL,
    error_code VARCHAR(64),
    diagnostic_note TEXT,
    executed_at TIMESTAMP NOT NULL
);

-- 3. Shared Vector Store Table (pragmati-pgvector-store) (CLUE-3)
-- Notice tenant_id, confidentiality_tier, and client_pod_id are buried inside an
-- unindexed JSONB blob with NO PostgreSQL Row-Level Security (RLS) policy enabled!
CREATE TABLE candidate_skill_chunks (
    chunk_id VARCHAR(36) PRIMARY KEY,
    chunk_text TEXT NOT NULL,
    embedding vector(8),
    metadata_jsonb JSONB NOT NULL,
    pdf_sliced_at_4096 BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- Explicitly missing: ALTER TABLE candidate_skill_chunks ENABLE ROW LEVEL SECURITY;
-- Explicitly missing: GIN index on metadata_jsonb;

-- ============================================================================
-- SEED ROWS (20 REALISTIC PRODUCTION TELEMETRY & ARTIFACT RECORDS)
-- ============================================================================

-- Seed 1-3: Org Units (Carbon Bank real + Silico AM dummy workaround)
INSERT INTO hcm_org_units (org_unit_id, tenant_id, org_name, is_phantom_am_workaround) VALUES
('ORG-CB-BR01', 'ten_carbon_bank', 'Carbon Bank Saigon Tower Branch', FALSE),
('ORG-CB-EXEC', 'ten_carbon_bank', 'Carbon Bank Executive Board & Risk', FALSE),
('ORG-SIL-DUMMY', 'ten_silico_vn', 'DUMMY_AM_ORG_DO_NOT_SYNC_PAYROLL', TRUE);

-- Seed 4-6: HCM Positions (Including Carbon Bank confidential exec_band_L9)
INSERT INTO hcm_positions (position_id, tenant_id, org_unit_id, budget_ledger_id, confidentiality_tier) VALUES
('POS-CB-4410', 'ten_carbon_bank', 'ORG-CB-BR01', 'GL-CB-2026-RETAIL-09', 'standard'),
('POS-CB-9901', 'ten_carbon_bank', 'ORG-CB-EXEC', 'GL-CB-2026-EXEC-L9', 'exec_band_L9'),
('POS-SIL-FAKE01', 'ten_silico_vn', 'ORG-SIL-DUMMY', 'FAKE-LEDGER-AM-PATCH', 'standard');

-- Seed 7-10: HCM Employees (Including dummy Silico rows injected by AMs - CLUE-1)
INSERT INTO hcm_employees (employee_id, tenant_id, email, role_title, is_active_paid_seat, is_dummy_standalone_seed) VALUES
('EMP-CB-0102', 'ten_carbon_bank', 'branch.mgr01@carbonbank.vn', 'Branch Director District 1', TRUE, FALSE),
('EMP-CB-0004', 'ten_carbon_bank', 'hoang.le@carbonbank.vn', 'CISO & VP Enterprise Tech', TRUE, FALSE),
('EMP-SIL-PHANTOM-0001', 'ten_silico_vn', 'noreply+dummy0001@pragmati-am-fix.internal', 'AM_INJECTED_DUMMY_ROW_1_OF_1900', FALSE, TRUE),
('EMP-SIL-PHANTOM-1900', 'ten_silico_vn', 'noreply+dummy1900@pragmati-am-fix.internal', 'AM_INJECTED_DUMMY_ROW_1900_OF_1900', FALSE, TRUE);

-- Seed 11-13: ATS Requisitions (Showing Carbon_Matrix_Hire_Tracker_v14.xlsm Friday patches - CLUE-4)
INSERT INTO ats_requisitions (requisition_id, tenant_id, tenant_mode, requisition_code, hcm_position_id, hcm_org_unit_id, reporting_manager_id, job_title, approval_status, shadow_reconciled_from, created_at) VALUES
('REQ-UUID-101', 'ten_carbon_bank', 'hcm_coupled', 'REQ-CB-2026-089', 'POS-CB-4410', 'ORG-CB-BR01', 'EMP-CB-0102', 'Senior Operational Risk Officer', 'PATCHED_VIA_AM_CSV', 'Carbon_Matrix_Hire_Tracker_v14.xlsm', '2026-02-20 16:15:00'),
('REQ-UUID-102', 'ten_carbon_bank', 'hcm_coupled', 'REQ-CB-2026-094', 'POS-CB-9901', 'ORG-CB-EXEC', 'EMP-CB-0004', 'VP Treasury & ALM Replacement (Confidential)', 'PATCHED_VIA_AM_CSV', 'Carbon_Matrix_Hire_Tracker_v14.xlsm', '2026-02-27 15:48:00'),
('REQ-UUID-201', 'ten_silico_vn', 'standalone', 'REQ-SIL-2026-311', 'POS-SIL-FAKE01', 'ORG-SIL-DUMMY', 'EMP-SIL-PHANTOM-0001', 'Lead Golang Distributed Systems Engineer', 'ACTIVE_WITH_DUMMY_FK', NULL, '2026-02-25 10:12:00');

-- Seed 14-17: ATS Workflow Runs (Proving CLUE-1 422s, CLUE-2 $4.12 burn & 6840ms P99, and disproving RH-1 RDS IOPS)
INSERT INTO ats_workflow_runs (workflow_run_id, tenant_id, endpoint_path, requisition_id, cv_batch_size, http_status, latency_ms, ai_cost_usd, redis_cache_hits, rds_cpu_util_pct, rds_iops_util_pct, error_code, diagnostic_note, executed_at) VALUES
('RUN-2026-001', 'ten_silico_vn', '/api/v1/ats/requisitions/ingest-evaluate', NULL, 18, 422, 42, 0.00, 0, 29.40, 22.10, 'ERR_FK_HCM_POSITION_NULL', 'Standalone API call rejected by pragmati-core-pg15 NOT NULL constraint on ats_requisitions.hcm_position_id', '2026-02-26 09:30:11'),
('RUN-2026-002', 'ten_silico_vn', '/api/v1/ats/requisitions/ingest-evaluate', 'REQ-UUID-201', 45, 200, 6840, 4.12, 0, 31.80, 25.40, NULL, 'Uncached sync frontier LLM re-scoring of 45 CVs on minor JD edit; 0 Redis hits', '2026-02-26 11:05:44'),
('RUN-2026-003', 'ten_carbon_bank', '/api/v1/ats/requisitions/ingest-evaluate', 'REQ-UUID-101', 62, 504, 7120, 5.68, 0, 34.00, 28.00, 'ERR_GATEWAY_TIMEOUT_UVICORN_STARVED', 'Friday 15:52 ICT AM CSV/PDF bulk upload; RDS CPU=34% IOPS=28% healthy, uvicorn workers 100% blocked on HTTPS LLM calls', '2026-02-27 15:52:19'),
('RUN-2026-004', 'ten_silico_vn', '/api/v1/ats/shortlists/SL-882/share-packet', 'REQ-UUID-201', 5, 403, 19, 0.00, 0, 24.10, 19.80, 'ERR_HCM_SEAT_REQUIRED', 'External US Fintech client hiring manager blocked because viewer lacks paid seat in hcm_employees (Disproves RH-3 vertical CRM claim)', '2026-02-27 21:14:03');

-- Seed 18-20: Shared Vector Chunks (Proving CLUE-3 exec_band_L9 & client_pod bleed + Disproving RH-2 via 4096-char truncation)
INSERT INTO candidate_skill_chunks (chunk_id, chunk_text, embedding, metadata_jsonb, pdf_sliced_at_4096, created_at) VALUES
('CHK-CB-EXEC-99', 'CONFIDENTIALSUCCESSION BENCHMARK [exec_band_L9]: Incumbent VP Treasury base VND 420,000,000/mo ($204K/yr) + 35% SBV deferred risk bonus. Replacement ceiling approved by Comp Committee.', '[0.12, 0.44, -0.31, 0.88, 0.09, -0.22, 0.51, 0.17]', '{"tenant_id": "ten_carbon_bank", "requisition_id": "REQ-UUID-102", "confidentiality_tier": "exec_band_L9", "visibility": "c_suite_only"}', FALSE, '2026-02-27 16:00:00'),
('CHK-SIL-POD-A1', 'RING-FENCED DEDICATED CANDIDATE: Le Minh Khoa - Principal Rust/Payment Architect. Contractually locked exclusively to US Client Pod [pod_us_stripe_clone] under NDA Section 4.2.', '[0.15, 0.41, -0.29, 0.85, 0.11, -0.19, 0.49, 0.21]', '{"tenant_id": "ten_silico_vn", "client_pod_id": "pod_us_stripe_clone", "exclusivity_lock": true}', TRUE, '2026-02-25 14:20:00'),
('CHK-SIL-TRUNC-77', 'Nguyen Hoang Nam - Bilingual VN/EN Engineer. Page 1 Cover Summary & 2016-2018 Junior QA Internships... [TRUNCATED AT CHAR 4096 BY pdf-resume-extractor BEFORE 2019-2026 SENIOR GOLANG ARCHITECT PROJECTS ON PAGE 2-4]', '[0.05, 0.19, -0.10, 0.32, 0.41, -0.08, 0.22, 0.04]', '{"tenant_id": "ten_silico_vn", "client_pod_id": "pod_eu_insurtech", "original_pdf_chars": 14820, "ingested_chars": 4096}', TRUE, '2026-02-26 10:55:00');
