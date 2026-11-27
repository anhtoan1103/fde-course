# Saturday Validation Clinic · Prep Questions & Change Log

**Bring to the clinic:**
- Draft Artifacts 6–10
- The mock-adapter demo: Silico requisition with no HCM rows → async evaluation → webhook to the mock ERP
- The 12 questions below, each with the artifact and assumption it tests

## 1 · Questions (12)

| # | Stakeholder | Question | Tests assumption in |
|---|---|---|---|
| 1 | Thao Vu (SH-5) · Carbon business | Do Branch Manager and Risk Committee always both approve, in parallel or in sequence? Does it vary by grade or branch? | Approval policy (Art. 8, B7) |
| 2 | Thao Vu (SH-5) | Where does the 46-day Time-to-Offer clock start and stop? Which in-app event should we measure it from? | Metric tree / Week 4 exit evidence |
| 3 | Khanh Bui (SH-6) · Carbon ops | Can we import the in-flight rows from `Carbon_Matrix_Hire_Tracker_v14.xlsm`? How many are open today? | R4 mitigation |
| 4 | Khanh Bui (SH-6) | What are the exact payroll lock dates for the next 4 weeks, and which fields does payroll reject most often? | SFTP adapter (B10), R5 |
| 5 | Hoang Le (SH-4) · Carbon CISO | What evidence lifts the security hold: pgTAP RLS report, redaction test log, audit-log sample? Who signs, and by when? | R2, ADR §7 |
| 6 | Hoang Le (SH-4) | Is redacted CV text allowed to reach an external LLM API, or must inference stay inside the Vietnam VPC? | `CandidateScoringPort` (Art. 8 #10) |
| 7 | Hoang Le (SH-4) | For Risk Committee reviewers: is a 72 h single-use magic link acceptable, or do you need IP or SSO restriction? | Guest review (B6) |
| 8 | Mai Truong (SH-8) · Silico business | For "<4 hours to shortlist": is that JD received → shortlist shared with the client? What batch sizes are typical? | k6 load test sizes (B13) |
| 9 | Mai Truong (SH-8) | Do US/EU client reviewers need an anonymized packet (no name, photo or school), or only PII-redacted? | Redacted view (Art. 8 #6) |
| 10 | Jason Dang (SH-7) · Silico CTO | Which events does Bench ERP need beyond `shortlist.approved` and `offer.accepted`? Is HMAC-SHA256 plus `event_id` dedupe acceptable? | Webhook contract (Art. 8 #8) |
| 11 | Jason Dang (SH-7) | How will you measure "<500 ms": our dispatch time or your ERP acknowledgement? What should happen when your ERP is down? | Webhook SLA, DLQ, R9 |
| 12 | Jason Dang (SH-7) | Can a candidate appear in more than one client pod (`exclusivity_lock`), or must pods be fully exclusive? | Vector RLS policy (B3) |

## 2 · Clinic Change Log (fill in after Saturday)

**Rule:** every assumption that changes gets a row, and every row names the artifact you updated, so reviewers can trace what moved since the draft.

| # | Assumption before clinic | What we heard (who) | Change made | Artifact & section updated | Date |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |
| 6 | | | | | |

**Assumptions most likely to change (check these first):**
- Approval order (Q1)
- External LLM egress allowed (Q6). If not, `CandidateScoringPort` needs an in-VPC model adapter and ADR §4 cost math changes.
- Webhook SLA definition (Q11)
- Pod exclusivity (Q12)
