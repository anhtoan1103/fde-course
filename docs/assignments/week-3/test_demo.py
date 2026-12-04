"""HTTP checks for the three Week 3 flows and their recovery paths."""

import json
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from server import Demo, create_server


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

    def api(self, path, body=None, token=None, key=None, expected=200):
        headers = {"Content-Type": "application/json"}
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

    def test_carbon_stages_and_payroll_release(self):
        recruiter, branch, risk, payroll = [
            self.actor("carbon-" + role) for role in ("recruiter", "branch", "risk", "payroll")
        ]
        self.api("/carbon/submit", {}, recruiter)
        self.api("/carbon/escalate", {}, recruiter)
        self.api("/carbon/offer", {}, recruiter, expected=409)
        self.api("/carbon/branch", {}, recruiter, expected=403)
        self.api("/carbon/branch", {}, branch)
        self.api("/carbon/offer", {}, recruiter)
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
        self.assertNotIn("example.invalid", json.dumps(public))
        measurement = self.api("/blind-packet/complete", prep, us)
        self.assertEqual(self.api("/blind-packet/complete", prep, us), measurement)
        stage_events = [e for e in self.api("/events", token=us) if e["event_name"] == "packet_preparation_completed"]
        self.assertEqual(len(stage_events), 1)
        self.assertEqual(stage_events[0]["properties"], measurement)
        self.assertNotIn(prep["preparation"], json.dumps(stage_events))
        self.api("/blind-packet", {"profile": "si-us"}, eu, expected=404)
        self.api("/guest", expected=401)
        expired = self.demo.token({"aud": "guest", "exp": 1, "scope": "redacted:read"})
        self.api("/guest?token=" + expired, expected=401)
        profile = {"profile": "si-shared"}
        self.assertEqual(self.api("/bench/roll-offs", profile, eu)["available_in_days"], 5)
        self.api("/bench/reserve", profile, eu)
        self.api("/bench/reserve", profile, us)
        first = self.api("/bench/handoff", profile, us)
        self.assertEqual(first, self.api("/bench/handoff", profile, us))
        self.assertEqual(self.api("/bench/roll-offs", profile, eu)["status"], "confirmed placement")
        self.api("/bench/handoff", profile, eu, expected=409)
        events = self.api("/events", token=eu)
        self.assertEqual(events[-1]["properties"]["collision_blocks"], 1)
        self.assertTrue(all(e["tenant_context"] == {"tenant": "silico", "pod": "eu"} for e in events))
        self.assertNotIn("example.invalid", json.dumps(events))


if __name__ == "__main__":
    unittest.main()
