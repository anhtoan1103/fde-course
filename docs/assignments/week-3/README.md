# TalentFlow Week 3 demo

## Run with Docker

From this folder, run:

```sh
docker compose up --build -d --wait
```

Open [the workbench](http://127.0.0.1:8767/). Docker runs the workbench and PostgreSQL. The database volume keeps seven bilingual sample CVs and nine source records. The workbench loads the catalog at startup. Restarting the workbench clears screening jobs, approval state, guest links, and event history.

## Try the three workflows

| Tab | First action | What to check |
| --- | --- | --- |
| CV screening | Click **Queue selected CVs**. | Duplicate entries merge by profile ID. Open **Page evidence**, review the flagged CV, and confirm the review. |
| Carbon approvals | Follow the suggested action for each role. | A locked mock payroll handoff stays held. After release, it is acknowledged under the same reference. |
| Silico blind shortlist | Start packet prep, create a shortlist, and inspect the guest view. | The guest view has a limited set of fields. Mark the packet ready to record the full preparation time. |

To try one CV on its own, choose **Carbon Bank · Recruiter**, expand **Choose sample CVs or retry a batch**, and select **Data platform engineering · Referral**. Its [five-page sample PDF](samples/cb-data-engineer.pdf) has matching structured page data in PostgreSQL.

The worker uses prepared page data. The guest view omits identity fields and private notes. It can include excerpts from the seeded pages, so use synthetic fixtures for the demo. The default Compose setup runs with mock scoring, VN-PaySync, and Bench ERP.

**Live events** shows the latest JSON. [Recorded Docker rehearsal](telemetry-rehearsal.json)

## Tests and shutdown

```sh
python -m unittest -v test_demo.py
docker compose down
```

The HTTP tests use Python 3.10+ and run with built-in fixtures. Run `python server.py` for the Python-only demo on port 8766. `docker compose down` keeps the PostgreSQL volume.
