# Week 2 Delivery · Dual-Pilot Feasibility Brief (Pragmati `FEAT-06` + `FEAT-07`)

**Team / author:** ____________ · **Due:** Sunday EOD · **Reviewed:** Monday (Session 5)

| # | Artifact | File | Audience |
|---|---|---|---|
| 6 | Combined DVF Scoreboard | [artifact-6-dvf-scoreboard.md](artifact-6-dvf-scoreboard.md) | Business stakeholders |
| 7 | Feasibility ADR (ADR-2026-001, standalone) | [artifact-7-adr-2026-001.md](artifact-7-adr-2026-001.md) | Technical stakeholders / ARB |
| 8 | Proposed Solution Architecture + API assumptions | [artifact-8-solution-architecture.md](artifact-8-solution-architecture.md) | Technical |
| 9 | 3-Week Prioritized Backlog (supersedes Art. 5) | [artifact-9-backlog.md](artifact-9-backlog.md) | Both |
| 10 | Risk Matrix (optional) | [artifact-10-risk-matrix.md](artifact-10-risk-matrix.md) | Both |
| — | Clinic questions + Change Log (cross-cutting gate) | [clinic-prep-and-change-log.md](clinic-prep-and-change-log.md) | Saturday clinic |

**Decision in one line:** One shared ATS core behind named ports, delivered incrementally. Silico's standalone path ships first (live end of Week 3), then Carbon's approvals and payroll adapter (renewal end of Week 4). AI scoring moves to an async, cached, redacted pipeline with a hard cost cap.

## Before submitting

- [ ] Fill in the author/team name in every file.
- [ ] After Saturday: complete the Change Log and update the affected artifacts.
- [ ] Check the **estimates marked as ours**, not from the data room:
  - eng-day sizes and the 26/30-day plan
  - option effort in ADR §2
  - the 91% cache-hit derivation and the $0.60 cold-run cap
  - risk L/I scores
  - DVF 1–5 scores and weights
  - the `/api/v2` versioning
- [ ] Regenerate PDFs if you edit the Markdown.
