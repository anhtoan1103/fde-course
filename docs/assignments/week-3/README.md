# TalentFlow Week 3 demo

## Run with Docker

From this folder, run:

```sh
docker compose up --build -d --wait
```

Open [the workbench](http://127.0.0.1:8767/). Docker runs the workbench and PostgreSQL. The database volume keeps 24 English-language sample CVs and 29 source records. The workbench loads the catalog at startup. Restarting the workbench clears screening jobs, approval state, guest links, and event history.

## Share through Cloudflare Tunnel

1. In Cloudflare One, add a self-hosted Access application for the entire `demo.toan.uk` hostname. Add an **Allow** policy for your email and your partner's email. Enable one-time PIN login if you use email codes. [Cloudflare Access setup](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)
2. In Cloudflare, create a remotely managed tunnel and copy its connector token. Add a **Published application** route for `demo.toan.uk` with service URL `http://workbench:8766`. The connector and workbench run on the same Compose network. [Cloudflare Tunnel setup](https://developers.cloudflare.com/tunnel/get-started/)
3. Run this from the demo folder in PowerShell. Enter the token at the masked local prompt.

```powershell
$tunnelInput = Read-Host "Cloudflare Tunnel token" -AsSecureString
$env:CLOUDFLARE_TUNNEL_TOKEN = [System.Net.NetworkCredential]::new("", $tunnelInput).Password
docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --wait tunnel
Remove-Item Env:CLOUDFLARE_TUNNEL_TOKEN
```

Test `https://demo.toan.uk` in a private window. Confirm Access requires sign-in, then verify that an allowed email can open the demo. Authorized visitors share the single synthetic demo workspace and can switch demo roles. Keep the computer and Docker running while the link is in use.

## Showcase controls

For keyless access in the hosted UI, set `OPENROUTER_DEMO_KEY` in the Render service environment and deploy. Use a dedicated key with a spending limit. Any visitor who chooses a recruiter role can use that budget for CV reviews. The server keeps the key out of browser responses. Remove the variable and redeploy to restore the per-request prompt.

On Render, each recruiter tab has separate AI simulation settings for each client. Reloading resets the switches. For a live model review, enter your own OpenRouter API key on a readable sample card and select **Find evidence with AI**. The demo server uses the key for that request and sends masked sample text and job criteria to OpenRouter. Your provider account may incur charges. The switches and manual fallback work without a key.

Open **Demo controls and live events** as a recruiter. Each tenant has its own AI switch and failure drill. Run a new sample batch after changing a switch. Uploaded PDFs continue to use local keyword screening. For a sample CV, **Preview masked AI input** shows the text prepared for the scorer and **Open sample PDF** opens the original. The review event records whether the recruiter requested the sample PDF before reviewing it. Silico guest excerpts mask known candidate names, email addresses and common phone formats. Review other identifying details before sharing.

## Download CVs for the demo

Choose **CV screening**, select the PDFs, then click **Upload CVs**.

| File | What to try |
| --- | --- |
| [New fictional candidate](samples/new-cv-minh-an-tran.pdf) | Upload this four-page CV to try a candidate outside the built-in catalog. |
| [Data engineer](samples/cb-data-engineer.pdf) and [duplicate copy](samples/cb-data-engineer-duplicate.pdf) | Select both files in one batch to see the duplicate merge. |
| [Scanned CV](samples/cb-scan-only.pdf) | Upload this image-only PDF to see the manual review path. |
| [Full synthetic CV catalog](synthetic-cvs.zip) | Extract the ZIP, then choose PDFs from the tenant and source folders. It contains 29 source records for 24 candidates. |

## Share a screened upload with a Silico client

Choose a Silico recruiter and upload a PDF under **CV screening**. Select **Create blind profile** on the screening result. Compare the extracted pages with the guest preview and open the guest link. The guest can request an interview. The recruiter can revoke the link. The guest receives supported skill labels, page numbers and any stated years of experience. Bench availability for an uploaded CV is unverified.

## Showcase the Silico interview and offer lock

1. In **Silico blind shortlist**, choose the shared Platform engineering candidate in the US pod. Check availability, create a blind packet and open the guest link.
2. In the guest tab, pick a technical discussion topic and click **Request interview**. Return to the recruiter tab and check availability again. The other pod sees a 48-hour interview warning without the first client's name.
3. In the originating pod, click **Record accepted offer**. Check the same candidate from the other pod. New submissions and competing placements are now blocked. The originating pod can confirm placement.
4. Click **Revoke guest link** on the original packet before switching roles, or keep the issuing recruiter tab open. Reload the guest link to verify it is unavailable. Links expire after 72 hours; revocation stops future access immediately. Demo server state is in memory.

## Try the three workflows

| Tab | First action | What to check |
| --- | --- | --- |
| CV screening | Choose PDFs and click **Upload CVs**. The sample batch is also available. | Identical PDFs merge in one batch. Open **Page evidence**, review the flagged CV, and confirm the review. |
| Carbon approvals | Open separate recruiter, branch, risk and payroll views on the same server. Each role sees the same requisition and its current owner. | Test the offer gate, then compare the held and acknowledged payroll receipt. |
| Silico blind shortlist | Select a candidate and click **Check availability**. | Create the blind packet, open the signed guest view, then confirm one placement after two tentative reservations. |

To try one CV on its own, choose **Carbon Bank · Recruiter**, expand **Choose sample CVs or retry a batch**, and select **Data platform engineering · Referral**. Its [five-page sample PDF](samples/cb-data-engineer.pdf) has matching structured page data in PostgreSQL.

To try an extraction failure, select **Operations analyst (scan only) · Referral** from the same list. The [five-page scan](samples/cb-scan-only.pdf) has no text layer. The worker records the unreadable pages and routes the CV to manual review without scoring it.

For the upload walkthrough, choose both sample PDF files above and click **Upload CVs**. The workbench accepts up to 120 PDFs and 30 MB per batch. Each PDF can be up to 3 MB and 30 pages. It reads the text by page in the background and keeps the results in the running demo. Scan-only PDFs go to **Needs review**. For a fully readable upload, click **Find evidence with AI**. Inspect the extracted text for personal details before choosing **Send to OpenRouter**. Initial keyword screening runs locally on the server.

The batch status shows **duplicates merged** for identical files within one upload. A file that exactly matches an accessible seed CV or an earlier upload also displays **Duplicate CV · already on file**. Docker keeps file fingerprints for later duplicate checks. **Saved CV results reused** appears when the workbench can reuse an extraction from its current session.

Click **Run all workspace CVs** to screen the samples and uploads visible to the current role together. A Carbon recruiter starts with 13 unique sample CVs. Uploading two distinct new PDFs brings the batch to 15. Use **Run selected samples** to screen only the checked fixtures. Compare the two distinct **Data platform engineering** profiles, the unreadable last page of **Application reliability**, and the **Quality engineering** profile with zero years. In the Silico US pod, **Mobile engineering** is available today.

Set a position and minimum years under **Job requirements**. Open **Required skills** or **Preferred skills** to search and tick the skills you want. Use **Add skill** inside either box to add a skill to the list and select it. Use **Add position** to start with blank skill lists. Choose at least one required skill before screening. The title labels the results, and the selected requirements drive the checks. The workbench saves custom skills and the last applied requirements for each position in this browser. The Data Platform Engineer preset requires five years, SQL and PostgreSQL, and prefers Airflow and Docker. Use the result filters to focus on candidates who meet the requirements or need review. Click a page citation to inspect the excerpt. **Apply to saved results** compares changed requirements without rereading CVs. Keyword matches use prepared page text. Unreadable CVs stay in recruiter review.

Each demo role keeps its own screening batch and requirements within the browser tab, including after a browser refresh. **Open this batch in another tab** uses the same job with independent filters. Use **Replace unreadable CV** or **Upload revised CV** on a result card to update one CV. **Record recruiter decision** saves a manual disposition and its reason alongside the document evidence.

On **Carbon approvals**, submit as the recruiter and click **Test offer before approval**. Show the server's HTTP 409 response, then have the branch manager review the hiring request before approving in their own view. Record the offer and use **Test onboarding before Risk clearance**. In the risk reviewer's view, check the recorded offer and open **Read CV evidence** to inspect the seeded candidate's CV by page. In the payroll view, request the handoff and show the held receipt and zero acknowledgments. Lift the mock lock to show the automatic acknowledgment under the same reference. **Retry handoff** checks that the reference is reused.

To demonstrate a rejection, open the Branch manager view and choose **Reject requisition**, or open the Risk reviewer view and choose **Reject risk clearance**. Enter a reason. The workflow stops and shows the reason to Recruiting. **Resubmit for review** returns it to the same review step. The rejection remains in approval history.

On **Silico blind shortlist**, select **Platform engineering**, check availability, and create the blind packet. Open the signed guest view, then mark the preview reviewed. **Test guest link expiry** opens a signed link that is already expired. For the collision check, reserve in US, switch to EU, and reserve again. Confirm one placement in EU, switch back to US, then try to confirm its tentative reservation. The second confirmation is blocked with HTTP 409.

The built-in sample batch uses prepared page data. The guest view omits identity fields and private notes. It can include excerpts from the seeded pages, so use synthetic fixtures for the demo. The workbench runs with keyword scoring, mock VN-PaySync, and mock Bench ERP.

For live AI evidence, set `OPENROUTER_API_KEY` and `OPENROUTER_CV_MODEL` in a private `.env` file. Use a model that your key allows and that supports structured outputs. From the course root, run `docker compose --env-file .env -f docs/assignments/week-3/compose.yaml up --build -d --wait`. Open the local workbench, run screening, and click **Find evidence with AI** on a readable sample CV. The optional job description adds context. The workbench sends seeded sample excerpts and job criteria. It verifies returned quotes against their pages and leaves the keyword result and recruiter decision in place.

**Live events** shows the latest JSON. [Recorded Docker rehearsal](telemetry-rehearsal.json)

## Tests and shutdown

```sh
python -m unittest -v test_demo.py
docker compose down
```

Install the dependencies from `requirements-docker.txt` before running the HTTP tests outside Docker. The tests use built-in fixtures and the sample PDFs. Run `python server.py` for the Python-only demo on port 8766. `docker compose down` keeps the PostgreSQL fixture volume.
