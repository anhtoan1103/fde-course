# TalentFlow Week 3 demo

## Run with Docker

From this folder, run:

```sh
docker compose up --build -d --wait
```

Open [the workbench](http://127.0.0.1:8767/). Docker runs the workbench and PostgreSQL. The database volume keeps seven English-language sample CVs and nine source records. The workbench loads the catalog at startup. Restarting the workbench, or clicking **Reset demo** in the header, clears screening jobs, saved extraction results, approval state, packets, guest links, and event history.

## Try the three workflows

Each tab shows its **case targets** at the top.

| Tab | First action | What to check |
| --- | --- | --- |
| CV screening | Click **Screen selected CVs**. | The job line reads "3 records → 2 candidates (1 duplicate merged)". The cost line shows **AI cost (mock price)** for the first read and $0.00 when you filter the saved results. Open **Page evidence**, review the flagged CV, and confirm the review. |
| Carbon approvals | Follow the suggested action for each role. | Each completed step adds a ✓ line with the role and time. A locked mock payroll handoff stays held; after release, it is acknowledged under the same reference. Payroll handoff, lock release and early escalation are under **More checks**. |
| Silico blind shortlist | Start packet prep, create a shortlist, and inspect the guest view. | **Left out of this packet** lists what the packet never copies: name, email, private pod notes and the internal profile ID. Mark the packet ready to record the full preparation time. Bench ERP checks are under **More checks**. |

Executive-band CVs are visible only to **Carbon Bank · Executive reviewer**, who sees a note saying so. Other roles see no sign that they exist.

To try one CV on its own, choose **Carbon Bank · Recruiter**, expand **Choose sample CVs or retry a batch**, and select **Data platform engineering · Referral**. Its [five-page sample PDF](samples/cb-data-engineer.pdf) has matching structured page data in PostgreSQL.

The worker uses prepared page data. The guest view omits identity fields and private notes. The guest packet also masks the known candidate name, email patterns and common phone formats in page excerpts. Other identifying details need recruiter review. Use synthetic sample CVs for the demo. The default Compose setup runs with mock scoring (so the AI cost is a mock price), VN-PaySync, and Bench ERP.

Each screening result also has **What the AI sees**, the page text with name, email and phone masked (the event logs counts only), and **Open full CV**, which opens the sample PDF only for roles allowed to see that CV.

The **FDE controls** drawer holds an AI screening switch per client, a **Simulate AI failure** drill, and **Live events**. With a client's AI off, or the failure drill on, new screenings go to manual review and the job still completes. **Reset demo** turns the switches back to their defaults.

**Live events** shows the latest JSON. [Recorded Docker rehearsal](telemetry-rehearsal.json)

## Tests and shutdown

```sh
python -m unittest -v test_demo.py
docker compose down
```

The HTTP tests use Python 3.10+ and run with built-in fixtures. Run `python server.py` for the Python-only demo on port 8766. `docker compose down` keeps the PostgreSQL volume.
