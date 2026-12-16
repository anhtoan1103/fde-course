"""HTTP checks for the three Week 3 flows and their recovery paths."""

import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from server import Demo, create_server, read_cv_pdf


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.demo = Demo()
        self.http = create_server(0, self.demo)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.demo.pool.shutdown()

    def api(self, path, body=None, token=None, key=None, expected=200, headers=None):
        extra = headers or {}
        headers = {"Content-Type": "application/json", **extra}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        request = Request(self.url + "/api" + path,
                          data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            self.assertEqual(response.status, expected, path)
            return json.load(response)

    def actor(self, actor):
        return self.api("/session", {"actor": actor})["token"]

    def intake(self, token, selected, key="batch"):
        return self.api("/batches", {"selected": selected}, token, key, expected=202)

    def finish(self, token, job):
        for _ in range(40):
            if job["status"] == "complete":
                return job
            time.sleep(.05)
            job = self.api("/jobs/" + job["id"], token=token)
        self.fail("Worker did not complete")

    def test_shared_screening_retry_cache_and_review(self):
        recruiter = self.actor("carbon-recruiter")
        picks = ["cb-banking", "cb-banking", "cb-partial"]
        job = self.intake(recruiter, picks)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(self.intake(recruiter, picks)["id"], job["id"])
        self.api("/batches", {"selected": ["cb-partial"]}, recruiter, "batch", expected=409)
        job = self.finish(recruiter, job)
        self.assertEqual(job["duplicates"], 1)
        self.assertEqual([len(row["evidence"]) for row in job["results"]], [7, 3])
        self.assertTrue(job["results"][1]["needs_review"])
        self.assertEqual(job["results"][1]["missing_pages"], [3])
        complete = "/jobs/" + job["id"] + "/complete-review"
        self.api(complete, {}, recruiter, expected=409)
        self.api("/jobs/" + job["id"] + "/filter", {"minimum_years": 8}, recruiter)
        self.api("/jobs/" + job["id"] + "/filter", {"minimum_years": 11}, recruiter)
        reviewed = self.api("/jobs/" + job["id"] + "/review", {"profile": "cb-partial"}, recruiter)
        self.assertTrue(reviewed["results"][1]["reviewed"])
        measurement = self.api(complete, {}, recruiter)
        self.assertEqual(self.api(complete, {}, recruiter), measurement)
        events = self.api("/events", token=recruiter)
        stage_events = [e for e in events if e["event_name"] == "screening_stage_completed"]
        self.assertEqual(len(stage_events), 1)
        self.assertEqual(stage_events[0]["properties"], {"duration_sec": measurement["duration_sec"], "cv_count": 2})
        self.assertEqual(sum(e["event_name"] == "cv_extracted" for e in events), 2)
        self.finish(recruiter, self.intake(recruiter, ["cb-banking"], "new-key"))
        extracts = [e for e in self.api("/events", token=recruiter) if e["event_name"] == "cv_extracted"]
        self.assertFalse(extracts[0]["properties"]["cache_hit"])
        self.assertTrue(extracts[-1]["properties"]["cache_hit"])

    def test_image_only_cv_stays_in_review_without_scoring(self):
        class Scorer:
            def score(self, staff, profile, evidence):
                if profile == "cb-scan-only":
                    raise AssertionError("A CV without text must not reach the scorer")
                return {"match_score": 0.8, "decision": "review"}, 0.008

        self.demo.scoring_adapter = Scorer()
        recruiter = self.actor("carbon-recruiter")
        self.api("/batches", {"selected": []}, recruiter, "empty", expected=400)
        job = self.finish(recruiter, self.intake(recruiter, ["cb-scan-only", "cb-data-engineer"]))
        scan, readable = job["results"]
        self.assertEqual(scan["decision"], "review")
        self.assertTrue(scan["needs_review"])
        self.assertIsNone(scan["years"])
        self.assertNotIn("match_score", scan)
        self.assertEqual(scan["missing_pages"], [1, 2, 3, 4, 5])
        self.assertEqual(scan["evidence"], [])
        self.assertEqual(len(readable["evidence"]), 5)
        path = "/jobs/" + job["id"]
        filtered = self.api(path + "/filter", {"minimum_years": 40}, recruiter)
        self.assertEqual([row["id"] for row in filtered], ["cb-scan-only"])
        self.api(path + "/complete-review", {}, recruiter, expected=409)
        self.api(path + "/review", {"profile": "cb-scan-only"}, recruiter)
        self.api(path + "/complete-review", {}, recruiter)
        events = self.api("/events", token=recruiter)
        failure = next(event for event in events if event["event_name"] == "cv_extraction_failed")
        self.assertEqual(failure["properties"]["token_cost_usd"], 0)
        self.assertEqual(failure["properties"]["page_count"], 5)

    def test_job_requirements_use_cached_citations_without_rejecting_partial_cvs(self):
        recruiter = self.actor("carbon-recruiter")
        selected = ["cb-data-associate", "cb-data-engineer", "cb-scan-only"]
        job = self.finish(recruiter, self.intake(recruiter, selected))
        route = f"/jobs/{job['id']}/filter"
        self.api(route, {"minimum_years": 0, "custom_position": True, "required_skills": [],
                         "preferred_skills": ["SQL"]}, recruiter, expected=400)
        custom_rows = self.api(route, {"minimum_years": 0, "custom_position": True,
                                       "required_skills": ["Android"]}, recruiter)
        self.assertFalse(any(row["job_match"]["status"] == "meets" for row in custom_rows))
        rows = self.api(route, {"minimum_years": 5, "required_skills": ["sql", "PostgreSQL"]}, recruiter)
        self.assertEqual([row["job_match"]["status"] for row in rows], ["meets", "review", "missing"])
        self.assertEqual(rows[0]["job_match"]["skills"], [{"skill": "sql", "pages": [2]},
                                                         {"skill": "PostgreSQL", "pages": [2]}])
        self.assertEqual(rows[1]["id"], "cb-scan-only")
        self.assertEqual(rows[2]["id"], "cb-data-associate")
        ranked = self.api(route, {"minimum_years": 0, "required_skills": ["SQL"],
                                  "preferred_skills": ["Airflow", "sql"]}, recruiter)
        self.assertEqual([row["id"] for row in ranked[:2]], ["cb-data-engineer", "cb-data-associate"])
        self.assertEqual(ranked[0]["job_match"]["preferred"], [{"skill": "Airflow", "pages": [2]}])
        self.assertEqual(ranked[1]["job_match"]["status"], "meets")
        next_rows = self.api(route, {"minimum_years": 0, "required_skills": ["Postgre"]}, recruiter)
        self.assertFalse(any(row["job_match"]["status"] == "meets" for row in next_rows))
        self.api(route, {"minimum_years": 0, "required_skills": ["SQL"] * 9}, recruiter, expected=400)
        events = self.api("/events", token=recruiter)
        self.assertEqual(sum(e["event_name"] == "cv_extracted" for e in events), 2)
        self.assertNotIn("PostgreSQL", json.dumps(events))

    def test_ai_review_verifies_quotes_and_checks_job_scope(self):
        class StubReview:
            model = "test-model"

            def review(self, brief, criteria, pages):
                return [
                    {"index": 0, "page": 1, "quote": "data quality checks"},
                    {"index": 1, "page": 2, "quote": "Android development"},
                ], .001

        recruiter = self.actor("carbon-recruiter")
        job = self.finish(recruiter, self.intake(recruiter, ["cb-data-engineer", "cb-scan-only"]))
        route = f"/jobs/{job['id']}/ai-review"
        request = {"profile": "cb-data-engineer", "position": "Data Engineer",
                   "required_skills": ["Data quality validation", "Android"]}
        self.api(route, request, recruiter, expected=404)
        self.demo.cv_review = StubReview()
        self.api(route, request, self.actor("silico-us"), expected=404)
        self.api(route, dict(request, profile="cb-scan-only"), recruiter, expected=400)
        result = self.api(route, request, recruiter)
        self.assertEqual(result["criteria"][0]["evidence"], {"page": 1, "quote": "data quality checks"})
        self.assertIsNone(result["criteria"][1]["evidence"])
        event = self.api("/events", token=recruiter)[-1]
        self.assertEqual(event["event_name"], "cv_ai_reviewed")
        self.assertEqual(event["properties"]["verified_count"], 1)
        self.assertNotIn("data quality checks", json.dumps(event))

    def test_remote_demo_controls_and_request_scoped_ai(self):
        with patch("server.Handler.local_controls", return_value=False):
            session = self.api("/session", {"actor": "carbon-recruiter"})
            self.assertTrue(session["review_key_required"])
            first = session["token"]
            second = self.actor("carbon-recruiter")
            self.api("/ai-controls", {"enabled": False}, first)
            off = self.finish(first, self.intake(first, ["cb-data-engineer"], "disabled"))
            self.assertIn("AI off", off["results"][0]["screening_source"])
            job = self.finish(second, self.intake(second, ["cb-data-engineer"], "enabled"))
            self.assertFalse(job["results"][0]["needs_review"])
            route = f"/jobs/{job['id']}/ai-review"
            body = {"profile": "cb-data-engineer", "position": "Data Engineer", "required_skills": ["SQL"]}
            self.api(route, body, second, expected=400)
            headers = {"X-OpenRouter-Key": "sk-or-test-request-only"}
            with patch("server.OpenRouterCVReview.review", return_value=([], 0)) as provider:
                self.api(route, body, first, expected=409, headers=headers)
                self.api(route, body, second, headers=headers)
                provider.assert_called_once()
            self.api(route, body, second, expected=400)
            self.assertNotIn("sk-or-test-request-only", json.dumps(self.api("/events", token=second)))
            from server import OpenRouterCVReview
            self.demo.hosted_review = OpenRouterCVReview("demo-secret", "openai/gpt-4.1-mini")
            hosted = self.api("/session", {"actor": "carbon-recruiter"})
            self.assertFalse(hosted["review_key_required"])
            self.assertTrue(hosted["ai_review"])
            self.assertNotIn("demo-secret", json.dumps(hosted))
            with patch.object(self.demo.hosted_review, "review", return_value=([], 0)) as provider:
                self.api(route, body, first, expected=409)
                self.api(route, body, self.actor("carbon-payroll"), expected=403)
                self.api(route, body, hosted["token"])
                provider.assert_called_once()

    def test_pdf_upload_extracts_pages_and_reuses_the_batch(self):
        recruiter = self.actor("carbon-recruiter")
        samples = Path(__file__).parent / "samples"
        names = ["cb-data-engineer.pdf"] * 5 + ["cb-scan-only.pdf"]
        body = b"".join(
            f'--upload\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n\r\n'.encode()
            + (samples / name).read_bytes() + b"\r\n" for name in names
        ) + b"--upload--\r\n"
        request = Request(self.url + "/api/batches/upload", data=body,
                          headers={"Content-Type": "multipart/form-data; boundary=upload",
                                   "Authorization": "Bearer " + recruiter, "Idempotency-Key": "pdf-test"})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 202)
            queued = json.load(response)
        self.assertEqual(queued["duplicates"], 4)
        self.assertEqual(queued["already_on_file"], 2)
        self.assertEqual(queued["cv_counts"]["new_uploads"], 0)
        job = self.finish(recruiter, queued)
        with urlopen(request, timeout=5) as response:
            self.assertEqual(json.load(response)["id"], job["id"])
        self.assertEqual(job["reused"], 0)
        request.add_header("Idempotency-Key", "pdf-new-batch")
        with urlopen(request, timeout=5) as response:
            repeat = self.finish(recruiter, json.load(response))
        self.assertNotEqual(repeat["id"], job["id"])
        self.assertEqual(repeat["duplicates"], 4)
        self.assertEqual(repeat["already_on_file"], 2)
        self.assertEqual(repeat["reused"], 1)
        rows = self.api("/jobs/" + job["id"] + "/filter",
                        {"minimum_years": 5, "required_skills": ["PostgreSQL"]}, recruiter)
        self.assertEqual([row["job_match"]["status"] for row in rows], ["meets", "review"])
        self.assertEqual(rows[0]["years"], 7)
        self.assertTrue(rows[0]["already_on_file"])
        self.assertEqual(rows[0]["job_match"]["skills"][0]["pages"], [2])
        self.assertTrue(rows[0]["ai_eligible"])
        self.assertFalse(rows[1]["ai_eligible"])
        preview = self.api(f"/jobs/{job['id']}/ai-input/{rows[0]['id']}", token=recruiter)
        self.assertIn("PostgreSQL", preview["pages"][1]["excerpt"])
        self.assertNotIn("@example.invalid", json.dumps(preview))
        route = f"/jobs/{job['id']}/ai-review"
        body = {"profile": rows[0]["id"], "position": "Data Engineer", "required_skills": ["SQL"]}
        from server import OpenRouterCVReview
        self.demo.cv_review = OpenRouterCVReview("test", "test-model")
        with patch.object(self.demo.cv_review, "review", return_value=([], 0)) as provider:
            self.api(route, body, recruiter, expected=400)
            self.api(route, dict(body, confirmed_upload=True), recruiter)
            provider.assert_called_once()
            self.assertEqual(provider.call_args.args[2], {p["page"]: p["excerpt"] for p in preview["pages"]})
        self.assertEqual(rows[1]["missing_pages"], [1, 2, 3, 4, 5])
        self.api("/jobs/" + job["id"], token=self.actor("silico-us"), expected=404)
        self.assertNotIn("cb-data-engineer.pdf", json.dumps(self.api("/events", token=recruiter)))

    def test_workspace_count_tracks_distinct_new_uploads_across_batches(self):
        def session(actor):
            return self.api("/session", {"actor": actor})

        before = session("silico-us")
        pdf = (Path(__file__).parent / "samples" / "new-cv-minh-an-tran.pdf").read_bytes()
        body = b'--test\r\nContent-Disposition: form-data; name="files"; filename="new.pdf"\r\n\r\n' + pdf + b"\r\n--test--\r\n"
        expected = {**before["cv_counts"], "new_uploads": 1}
        for key in ("first", "first", "second"):
            request = Request(self.url + "/api/batches/upload", data=body, headers={
                "Content-Type": "multipart/form-data; boundary=test", "Idempotency-Key": key,
                "Authorization": "Bearer " + before["token"],
            })
            with urlopen(request, timeout=5) as response:
                self.assertEqual(json.load(response)["cv_counts"], expected)
        self.assertEqual(session("silico-us")["cv_counts"], expected)
        self.assertEqual(session("silico-eu")["cv_counts"]["new_uploads"], 0)

    def test_uploaded_blind_profile_only_shares_supported_skills_and_page_numbers(self):
        from server import ACTORS

        us = self.actor("silico-us")
        text = "Jules Lin | jules@example.invalid | github.com/jules | 6 years of experience with PostgreSQL."
        with patch("server.read_cv_pdf", return_value=([text], None)):
            with self.demo.lock:
                batch = self.demo.upload_batch(ACTORS["silico-us"], "blind-test", [("Jules-Lin.pdf", b"fixture")])
            job = self.finish(us, batch)
        route = "/jobs/" + job["id"] + "/blind-profile"
        selection = {"profile": job["results"][0]["id"]}
        self.api(route, selection, self.actor("silico-eu"), expected=404)
        self.api(route, selection, self.actor("carbon-recruiter"), expected=403)
        packet = self.api(route, selection, us, expected=201)
        token = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
        guest = self.api("/guest?token=" + token)
        self.assertEqual(guest, packet["preview"])
        self.assertEqual(guest["evidence"], ["Page 1 mentions PostgreSQL."])
        self.assertEqual(guest["experience_years"], 6)
        for private in ("Jules", "example.invalid", "github.com"):
            self.assertNotIn(private, json.dumps(guest))
        self.api("/guest/interview", {"token": token, "signal": "Technical depth"})
        self.api("/blind-packet/" + packet["packet_id"] + "/revoke", {}, us)
        self.api("/guest?token=" + token, expected=404)

    def test_run_all_screens_13_carbon_samples_and_two_new_uploads(self):
        from zipfile import ZipFile

        token = self.actor("carbon-recruiter")
        samples = Path(__file__).parent / "samples"
        with ZipFile(samples / "pragmati-demo-10-cvs.zip") as archive:
            files = [(name, archive.read(name)) for name in archive.namelist()[:2]]
        batch_files = files + [files[0], ("existing.pdf", (samples / "cb-data-engineer.pdf").read_bytes())]
        body = b"".join(f'--cv\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n\r\n'.encode()
                        + pdf + b"\r\n" for name, pdf in batch_files) + b"--cv--\r\n"
        request = Request(self.url + "/api/batches/upload", data=body, headers={
            "Content-Type": "multipart/form-data; boundary=cv", "Idempotency-Key": "upload",
            "Authorization": "Bearer " + token,
        })
        with urlopen(request, timeout=5) as response:
            self.assertEqual(json.load(response)["cv_counts"], {"samples": 13, "new_uploads": 2})
        job = self.finish(token, self.api("/batches/workspace", {}, token, "all", expected=202))
        self.assertEqual(job["total"], 15)
        self.assertEqual(len(job["results"]), 15)
        uploaded = [row for row in job["results"] if row.get("uploaded")]
        self.assertCountEqual([row["focus"] for row in uploaded], [name for name, _ in files])
        self.assertTrue(all(row["evidence"] for row in uploaded))
        self.assertEqual(self.api("/batches/workspace", {}, token, "all", expected=202)["id"], job["id"])
        other = self.actor("silico-us")
        separate = self.finish(other, self.api("/batches/workspace", {}, other, "all", expected=202))
        self.assertFalse(any(row.get("uploaded") for row in separate["results"]))

    def test_retry_extracts_only_missing_pages_of_an_unchanged_pdf(self):
        from pypdf import PageObject, PdfReader, PdfWriter

        samples = Path(__file__).parent / "samples"
        readable = PdfReader(samples / "cb-data-engineer.pdf")
        scan = PdfReader(samples / "cb-scan-only.pdf")
        partial = PdfWriter()
        for page in (readable.pages[0], scan.pages[0], readable.pages[1]):
            partial.add_page(page)
        stream = BytesIO()
        partial.write(stream)
        pages, _ = read_cv_pdf(stream.getvalue())
        self.assertIsNone(pages[1])
        saved = {number: page for number, page in enumerate(pages, 1) if page}
        with patch.object(PageObject, "extract_text", autospec=True, side_effect=PageObject.extract_text) as extract:
            retried, _ = read_cv_pdf(stream.getvalue(), saved)
        self.assertEqual(retried, pages)
        self.assertEqual(extract.call_count, 1)

    def test_screening_resumes_and_processes_only_the_changed_cv(self):
        recruiter = self.actor("carbon-recruiter")
        other_pod = self.actor("silico-us")
        queued = self.intake(recruiter, ["cb-banking", "cb-partial"])
        self.assertEqual(self.api("/batches/lookup?key=batch", token=recruiter)["id"], queued["id"])
        self.api("/batches/lookup?key=batch", token=other_pod, expected=404)
        job = self.finish(recruiter, queued)
        path = "/jobs/" + job["id"]
        self.api(path + "/review", {"profile": "cb-partial", "decision": "shortlist"}, recruiter, expected=400)
        marked = self.api(path + "/review", {"profile": "cb-partial", "decision": "shortlist",
                                            "reason": "Recruiter verified equivalent experience"}, recruiter)
        self.assertEqual(marked["results"][1]["recruiter_decision"]["decision"], "shortlist")
        file = Path(__file__).parent / "samples" / "cb-data-engineer.pdf"
        body = b'--cv\r\nContent-Disposition: form-data; name="files"; filename="revision.pdf"\r\n\r\n'
        body += file.read_bytes() + b"\r\n--cv--\r\n"
        request = Request(self.url + "/api" + path + "/replace/cb-partial", data=body,
                          headers={"Content-Type": "multipart/form-data; boundary=cv",
                                   "Authorization": "Bearer " + recruiter})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 202)
            pending = json.load(response)
        self.assertEqual(pending["replacement"], "cb-partial")
        for _ in range(50):
            updated = self.api(path, token=recruiter)
            if not updated.get("replacement"):
                break
            time.sleep(.05)
        self.assertEqual(updated["results"][0], job["results"][0])
        revised = updated["results"][1]
        self.assertEqual(revised["version"], 2)
        self.assertFalse(revised["needs_review"])
        self.assertNotIn("recruiter_decision", revised)
        self.assertTrue(any("PostgreSQL" in page["excerpt"] for page in revised["evidence"]))
        events = self.api("/events", token=recruiter)
        self.assertEqual(sum(e["event_name"] == "cv_extracted" for e in events), 3)
        self.assertNotIn("Recruiter verified equivalent experience", json.dumps(events))

    def test_executive_and_pod_scope(self):
        carbon = self.actor("carbon-recruiter")
        executive = self.actor("carbon-executive")
        self.assertNotIn("cb-executive", [r["id"] for r in self.api("/fixtures", token=carbon)])
        self.assertIn("cb-executive", [r["id"] for r in self.api("/fixtures", token=executive)])
        self.api("/batches", {"selected": ["cb-executive"]}, carbon, "scope", expected=404)
        us, eu = self.actor("silico-us"), self.actor("silico-eu")
        self.assertNotIn("si-us", [r["id"] for r in self.api("/fixtures", token=eu)])
        a = self.finish(us, self.intake(us, ["si-shared"]))
        b = self.finish(eu, self.intake(eu, ["si-shared"]))
        self.assertEqual(len(a["results"][0]["evidence"]), 9)
        self.assertIn("US pod fixture", a["results"][0]["private_note"])
        self.assertIn("EU pod fixture", b["results"][0]["private_note"])
        self.api("/jobs/" + a["id"], token=eu, expected=404)

    def test_optional_scorer_uses_only_page_evidence_and_recovers(self):
        class Scorer:
            def score(self, staff, profile, evidence):
                if profile == "si-us":
                    raise TimeoutError("simulated unavailable lab")
                assert staff.pod == "us"
                assert all(set(page) == {"page", "excerpt"} for page in evidence)
                return {"match_score": 0.82, "decision": "shortlist", "screening_source": "local TalentFlow lab"}, 0.01

        self.demo.scoring_adapter = Scorer()
        recruiter = self.actor("silico-us")
        job = self.finish(recruiter, self.intake(recruiter, ["si-shared", "si-us"]))
        scored, fallback = job["results"]
        self.assertEqual(scored["screening_source"], "local TalentFlow lab")
        self.assertEqual(scored["match_score"], 0.82)
        self.assertTrue(fallback["needs_review"])
        self.assertEqual(fallback["decision"], "review")
        events = self.api("/events", token=recruiter)
        self.assertTrue(any(event["properties"].get("lab_unavailable") for event in events))

    def test_ai_failure_requires_review_but_preserves_evidenced_match(self):
        token = self.actor("carbon-recruiter")
        self.api("/ai-controls", {"failure": True}, token)
        job = self.finish(token, self.intake(token, ["cb-data-engineer", "cb-scan-only"]))
        route = "/jobs/" + job["id"]
        criteria = {"minimum_years": 5, "required_skills": ["SQL", "PostgreSQL"]}
        rows = self.api(route + "/filter", criteria, token)
        self.assertEqual([row["job_match"]["status"] for row in rows], ["meets", "review"])
        self.assertTrue(rows[0]["needs_review"])
        self.api(route + "/complete-review", {}, token, expected=409)
        self.api(route + "/review", {"profile": "cb-data-engineer"}, token)
        reviewed = self.api(route + "/filter", criteria, token)[0]
        self.assertTrue(reviewed["reviewed"])
        self.assertEqual(reviewed["job_match"]["status"], "meets")

    def test_tenant_ai_controls_override_saved_scoring(self):
        carbon = self.actor("carbon-recruiter")
        silico = self.actor("silico-us")
        self.api("/ai-controls", {"enabled": False}, self.actor("carbon-payroll"), expected=403)
        self.finish(carbon, self.intake(carbon, ["cb-banking"], "warm"))
        self.api("/ai-controls", {"enabled": False}, carbon)
        disabled = self.finish(carbon, self.intake(carbon, ["cb-banking"], "off"))
        self.assertTrue(disabled["results"][0]["needs_review"])
        self.assertIn("AI off", disabled["results"][0]["screening_source"])
        other = self.finish(silico, self.intake(silico, ["si-shared"], "other"))
        self.assertFalse(other["results"][0]["needs_review"])
        self.api("/ai-controls", {"enabled": True}, carbon)
        self.api("/ai-controls", {"failure": True}, carbon)
        failed = self.finish(carbon, self.intake(carbon, ["cb-banking"], "fail"))
        self.assertIn("AI unavailable", failed["results"][0]["screening_source"])
        self.api("/ai-controls", {"failure": False}, carbon)
        recovered = self.finish(carbon, self.intake(carbon, ["cb-banking"], "restore"))
        self.assertFalse(recovered["results"][0]["needs_review"])

    def test_masked_input_matches_scorer_and_guest_excerpts(self):
        profile = "si-shared"
        item = dict(self.demo.cvs[profile])
        name = item["identity"]["name"]
        item["pages"] = [f"{name.upper()} | test@example.invalid | +1 202 555 0123"]
        self.demo.cvs = {**self.demo.cvs, profile: item}
        sent = []
        class Scorer:
            def score(self, staff, profile, pages):
                sent.extend(pages)
                return {"decision": "review"}, 0
        self.demo.scoring_adapter = Scorer()
        actor = self.actor("silico-us")
        job = self.finish(actor, self.intake(actor, [profile]))
        route = "/jobs/" + job["id"] + "/ai-input/" + profile
        view = self.api(route, token=actor)
        self.api(route, token=self.actor("silico-eu"), expected=404)
        self.assertEqual(view["pages"], sent)
        self.assertEqual(view["counts"], {"name": 2, "email": 2, "phone": 1})
        packet = self.api("/blind-packet", {"profile": profile}, actor, expected=201)
        token = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
        guest = self.api("/guest?" + urlencode({"token": token}))
        self.assertEqual(guest["evidence"], ["[NAME] | [EMAIL] | [PHONE]"])
        self.assertNotIn("test@example.invalid", json.dumps(self.api("/events", token=actor)))

    def test_carbon_rejection_blocks_progress_and_returns_to_the_same_reviewer(self):
        recruiter, branch, risk = [
            self.actor("carbon-" + role) for role in ("recruiter", "branch", "risk")
        ]
        self.api("/carbon/submit", {}, recruiter)
        self.api("/carbon/reject-branch", {"reason": "Wrong role"}, recruiter, expected=403)
        self.api("/carbon/reject-branch", {"reason": " "}, branch, expected=400)
        rejected = self.api("/carbon/reject-branch", {"reason": "Confirm budget owner"}, branch)
        self.assertEqual(rejected["rejection"]["reason"], "Confirm budget owner")
        self.api("/carbon/offer", {}, recruiter, expected=409)
        self.api("/carbon/branch", {}, branch, expected=409)
        self.api("/carbon/resubmit", {}, branch, expected=403)
        submitted = self.api("/carbon/resubmit", {}, recruiter)
        self.assertEqual(submitted["stage"], "awaiting branch")
        self.assertIsNone(submitted["rejection"])
        self.api("/carbon/branch", {}, branch)
        self.api("/carbon/offer", {}, recruiter)
        rejected = self.api("/carbon/reject-risk", {"reason": "Verify offer details"}, risk)
        self.assertEqual(rejected["stage"], "offer issued")
        self.api("/carbon/onboard", {}, recruiter, expected=409)
        submitted = self.api("/carbon/resubmit", {}, recruiter)
        self.assertEqual(submitted["stage"], "offer issued")
        self.api("/carbon/risk", {}, risk)
        self.api("/carbon/onboard", {}, recruiter)
        history = self.api("/carbon", token=recruiter)["history"]
        self.assertEqual([entry["reason"] for entry in history if "reason" in entry],
                         ["Confirm budget owner", "Verify offer details"])
        self.assertNotIn("Verify offer details", json.dumps(self.api("/events", token=recruiter)))

    def test_carbon_stages_and_payroll_release(self):
        recruiter, branch, risk, payroll = [
            self.actor("carbon-" + role) for role in ("recruiter", "branch", "risk", "payroll")
        ]
        brief = self.api("/carbon", token=branch)
        self.assertEqual(brief["brief"]["opening"], "1 backfill")
        self.assertEqual(brief["candidate"]["years"], 7)
        self.assertIn("PostgreSQL", brief["candidate"]["pages"][1]["excerpt"])
        self.assertNotIn("email", brief["candidate"])
        self.assertIsNone(self.api("/carbon", token=payroll)["candidate"])
        self.api("/carbon", token=self.actor("silico-us"), expected=404)
        self.api("/carbon/submit", {}, recruiter)
        self.api("/carbon/offer", {"check_only": True}, recruiter, expected=409)
        self.api("/carbon/escalate", {}, recruiter)
        self.api("/carbon/offer", {}, recruiter, expected=409)
        self.api("/carbon/branch", {}, recruiter, expected=403)
        self.api("/carbon/branch", {}, branch)
        self.assertTrue(self.api("/carbon/offer", {"check_only": True}, recruiter)["allowed"])
        self.assertEqual(self.api("/carbon", token=recruiter)["stage"], "branch approved")
        self.api("/carbon/offer", {}, recruiter)
        risk_case = self.api("/carbon", token=risk)
        self.assertEqual(risk_case["candidate"]["name"], brief["candidate"]["name"])
        self.assertEqual(risk_case["history"][-1]["action"], "offer")
        self.api("/carbon/onboard", {"check_only": True}, recruiter, expected=409)
        self.api("/carbon/onboard", {}, recruiter, expected=409)
        self.api("/carbon/risk", {}, risk)
        self.api("/carbon/onboard", {}, recruiter)
        held = self.api("/carbon/handoff", {}, payroll)
        self.assertEqual(held["payroll"], "held")
        released = self.api("/carbon/unlock", {}, payroll)
        self.assertEqual(released["payroll"], "acknowledged")
        result = self.api("/carbon/handoff", {}, payroll)
        self.assertEqual(result["payroll_reference"], held["payroll_reference"])
        self.assertEqual(released["payroll_reference"], held["payroll_reference"])
        history = self.api("/carbon", token=recruiter)["history"]
        branch = next(entry for entry in history if entry["action"] == "branch")
        self.assertEqual(branch["role"], "branch manager")
        self.assertEqual([entry["payroll"] for entry in history if entry["action"] in {"handoff", "unlock"}],
                         ["held", "acknowledged", "acknowledged"])

    def test_interview_retry_does_not_extend_the_48_hour_window(self):
        start = int(time.time())
        profile = {"profile": "si-shared"}
        with patch("server.time.time", return_value=start) as clock:
            us = self.actor("silico-us")
            packet = self.api("/blind-packet", profile, us, expected=201)
            guest = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
            request = {"token": guest, "signal": "Technical depth"}
            self.api("/guest/interview", request)
            clock.return_value = start + 48 * 3600 - 1
            eu = self.actor("silico-eu")
            us = self.actor("silico-us")
            self.api("/guest/interview", request)
            self.assertTrue(self.api("/bench/roll-offs", profile, eu)["interview_elsewhere"])
            clock.return_value += 1
            self.assertFalse(self.api("/bench/roll-offs", profile, eu)["interview_elsewhere"])
            self.api("/bench/accept-offer", profile, us, expected=409)
            self.api("/guest/interview", request)
            self.assertTrue(self.api("/bench/roll-offs", profile, eu)["interview_elsewhere"])

    def test_guest_link_expires_for_both_reading_and_requesting_an_interview(self):
        start = int(time.time())
        profile = {"profile": "si-shared"}
        with patch("server.time.time", return_value=start) as clock:
            packet = self.api("/blind-packet", profile, self.actor("silico-us"), expected=201)
            guest = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
            route = "/guest?" + urlencode({"token": guest})
            clock.return_value = start + 72 * 3600 - 1
            self.api(route)
            clock.return_value += 1
            self.api(route, expected=401)
            self.api("/guest/interview", {"token": guest, "signal": "Technical depth"}, expected=401)
            status = self.api("/bench/roll-offs", profile, self.actor("silico-us"))
            self.assertFalse(status["interview_here"])
            self.assertFalse(status["reserved"])

    def test_only_one_pod_can_accept_competing_offers(self):
        profile = {"profile": "si-shared"}
        recruiters = [self.actor("silico-us"), self.actor("silico-eu")]
        for recruiter in recruiters:
            packet = self.api("/blind-packet", profile, recruiter, expected=201)
            guest = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
            self.api("/guest/interview", {"token": guest, "signal": "Technical depth"})

        ready = threading.Barrier(2, timeout=5)

        def accept(recruiter):
            ready.wait()
            request = Request(self.url + "/api/bench/accept-offer", data=json.dumps(profile).encode(),
                              headers={"Content-Type": "application/json", "Authorization": "Bearer " + recruiter})
            try:
                with urlopen(request, timeout=3) as response:
                    return response.status
            except HTTPError as error:
                with error:
                    return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(accept, recruiters))
        self.assertCountEqual(statuses, [200, 409])
        for recruiter, code in zip(recruiters, statuses):
            status = self.api("/bench/roll-offs", profile, recruiter)
            self.assertEqual(status["offer_here"], code == 200)
            self.assertEqual(status["blocked"], code == 409)

    def test_interview_warning_offer_lock_and_guest_revocation(self):
        us, eu = self.actor("silico-us"), self.actor("silico-eu")
        profile = {"profile": "si-shared"}
        packet = self.api("/blind-packet", profile, us, expected=201)
        other = self.api("/blind-packet", profile, eu, expected=201)
        self.assertEqual(packet["expires_in_sec"], 72 * 3600)
        def request_for(link):
            return {"token": parse_qs(urlsplit(link["guest_path"]).query)["guest"][0],
                    "signal": "Technical depth"}
        request = request_for(packet)
        self.api("/bench/accept-offer", profile, us, expected=409)
        self.api("/guest/interview", request)
        self.api("/guest/interview", request)
        status = self.api("/bench/roll-offs", profile, eu)
        self.assertTrue(status["interview_elsewhere"])
        self.assertFalse(status["blocked"])
        events = self.api("/events", token=us)
        self.assertEqual(sum(e["event_name"] == "guest_interview_requested" for e in events), 1)
        self.api("/bench/accept-offer", profile, us)
        self.assertTrue(self.api("/bench/roll-offs", profile, eu)["blocked"])
        self.api("/bench/accept-offer", profile, eu, expected=409)
        self.api("/blind-packet", profile, eu, expected=409)
        self.api("/guest/interview", request_for(other), expected=409)
        self.api("/bench/reserve", profile, eu, expected=409)
        self.api("/bench/handoff", profile, eu, expected=409)
        revoke = "/blind-packet/" + packet["packet_id"] + "/revoke"
        self.api(revoke, {}, eu, expected=404)
        self.api(revoke, {}, us)
        self.api("/guest?" + urlencode({"token": request["token"]}), expected=404)
        self.api("/guest/interview", request, expected=404)
        self.api("/bench/handoff", profile, us)

    def test_blind_guest_view_and_confirmed_placement(self):
        us, eu = self.actor("silico-us"), self.actor("silico-eu")
        prep = self.api("/blind-packet/start", {"profile": "si-shared"}, us, expected=201)
        self.api("/blind-packet/complete", prep, eu, expected=404)
        self.api("/blind-packet/complete", prep, us, expected=409)
        self.api("/blind-packet", {"profile": "si-us", **prep}, us, expected=409)
        packet = self.api("/blind-packet", {"profile": "si-shared", **prep}, us, expected=201)
        guest_token = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
        guest_route = "/guest?" + urlencode({"token": guest_token})
        public = self.api(guest_route)
        self.assertEqual(set(public), {"brand", "profile", "focus", "experience_years", "evidence"})
        self.assertIn("US pod fixture", packet["staff_preview"]["pod_note"])
        self.assertNotIn(packet["staff_preview"]["name"], json.dumps(public))
        self.assertNotIn(packet["staff_preview"]["pod_note"], json.dumps(public))
        self.assertNotIn("example.invalid", json.dumps(public))
        measurement = self.api("/blind-packet/complete", prep, us)
        self.assertEqual(self.api("/blind-packet/complete", prep, us), measurement)
        stage_events = [e for e in self.api("/events", token=us) if e["event_name"] == "packet_preparation_completed"]
        self.assertEqual(len(stage_events), 1)
        self.assertEqual(stage_events[0]["properties"], measurement)
        self.assertNotIn(prep["preparation"], json.dumps(stage_events))
        self.api("/blind-packet", {"profile": "si-us"}, eu, expected=404)
        self.api("/guest", expected=401)
        expired = parse_qs(urlsplit(packet["expired_guest_path"]).query)["guest"][0]
        self.api("/guest?token=" + expired, expected=401)
        profile = {"profile": "si-shared"}
        self.assertEqual(self.api("/bench/roll-offs", profile, eu)["available_in_days"], 5)
        self.api("/bench/reserve", profile, eu)
        self.api("/bench/reserve", profile, us)
        self.assertTrue(self.api("/bench/roll-offs", profile, eu)["reserved"])
        self.assertTrue(self.api("/bench/roll-offs", profile, us)["reserved"])
        first = self.api("/bench/handoff", profile, us)
        self.assertEqual(first, self.api("/bench/handoff", profile, us))
        self.assertEqual(self.api("/bench/roll-offs", profile, eu)["status"], "confirmed placement")
        self.assertFalse(self.api("/bench/roll-offs", profile, eu)["placed_here"])
        self.api("/bench/handoff", profile, eu, expected=409)
        events = self.api("/events", token=eu)
        self.assertEqual(events[-1]["properties"]["collision_blocks"], 1)
        self.assertTrue(all(e["tenant_context"] == {"tenant": "silico", "pod": "eu"} for e in events))
        self.assertNotIn("example.invalid", json.dumps(events))


if __name__ == "__main__":
    unittest.main()
