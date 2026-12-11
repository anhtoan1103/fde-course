"""HTTP checks for the three Week 3 flows and their recovery paths."""

from datetime import datetime, timedelta
from html.parser import HTMLParser
import json
from pathlib import Path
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

    def test_review_metric_counts_each_decision_once(self):
        recruiter = self.actor("carbon-recruiter")
        job = self.finish(recruiter, self.intake(recruiter, ["cb-banking", "cb-partial"]))
        path = "/cvs/cb-banking/pdf?job=" + job["id"]
        self.assertEqual(self.raw(path, recruiter)[0], 200)
        self.assertEqual(self.raw(path, recruiter)[0], 200)
        review = "/jobs/" + job["id"] + "/review"
        for profile in ["cb-banking", "cb-banking", "cb-partial"]:
            self.api(review, {"profile": profile}, recruiter)
        events = self.api("/events", token=recruiter)
        flags = [e["properties"]["pdf_requested_before_review"] for e in events
                 if e["event_name"] == "candidate_reviewed"]
        self.assertEqual(flags, [True, False])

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

    def test_guest_and_preview_share_masked_page_evidence(self):
        profile = self.demo.cvs["si-shared"].copy()
        self.demo.cvs = {**self.demo.cvs, "si-shared": profile}
        profile["identity"] = {"name": "Sample Reviewer"}
        profile["pages"] = ["SAMPLE REVIEWER, sample@example.invalid, +1 202 555 0123", None]
        token = self.actor("silico-us")
        packet = self.api("/blind-packet", {"profile": "si-shared"}, token, expected=201)
        guest = parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]
        self.assertEqual(packet["preview"], self.api("/guest?" + urlencode({"token": guest})))
        self.assertEqual(packet["preview"]["evidence"], ["[NAME], [EMAIL], [PHONE]"])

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

    def test_ai_cost_comes_from_extraction_and_cache(self):
        recruiter = self.actor("carbon-recruiter")
        job = self.finish(recruiter, self.intake(recruiter, ["cb-banking", "cb-banking", "cb-partial"]))
        self.assertEqual((job["ai_cost_usd"], job["cache_hits"], job["ai_cost_mock"]), (0.016, 0, True))
        extracts = [e for e in self.api("/events", token=recruiter) if e["event_name"] == "cv_extracted"]
        self.assertEqual(round(sum(e["properties"]["token_cost_usd"] for e in extracts), 6), job["ai_cost_usd"])
        again = self.finish(recruiter, self.intake(recruiter, ["cb-banking", "cb-partial"], "second"))
        self.assertEqual((again["ai_cost_usd"], again["cache_hits"]), (0, 2))

    def test_executive_access_note_only_for_executive_reviewer(self):
        for actor in ("carbon-recruiter", "carbon-branch", "carbon-risk", "carbon-payroll", "silico-us", "silico-eu"):
            note = self.api("/fixtures/access-note", token=self.actor(actor))
            self.assertEqual(note, {}, actor)
        executive = self.api("/fixtures/access-note", token=self.actor("carbon-executive"))
        self.assertEqual(executive, {"executive_only_count": 1})
        leaked = json.dumps(executive)
        for detail in ("cb-executive", "Executive accounting", "example.invalid", "exec_band"):
            self.assertNotIn(detail, leaked)
        self.api("/fixtures/access-note", expected=401)

    def test_carbon_trail_records_role_and_time_per_step(self):
        recruiter, branch, risk = [self.actor("carbon-" + role) for role in ("recruiter", "branch", "risk")]
        self.assertEqual(self.api("/carbon", token=recruiter)["trail"], [])
        self.api("/carbon/submit", {}, recruiter)
        self.api("/carbon/branch", {}, recruiter, expected=403)
        self.api("/carbon/offer", {}, recruiter, expected=409)
        self.api("/carbon/branch", {}, branch)
        self.api("/carbon/escalate", {}, recruiter)
        self.api("/carbon/escalate", {}, recruiter)
        self.api("/carbon/offer", {}, recruiter)
        trail = self.api("/carbon/risk", {}, risk)["trail"]
        self.assertEqual([(s["action"], s["role"]) for s in trail], [
            ("submit", "recruiter"), ("branch", "branch manager"), ("escalate", "recruiter"),
            ("offer", "recruiter"), ("risk", "risk reviewer"),
        ])
        for step in trail:
            self.assertEqual(datetime.fromisoformat(step["at"]).utcoffset(), timedelta(0))
        events = [e for e in self.api("/events", token=recruiter) if e["event_name"] == "carbon_step"]
        self.assertTrue(all("trail" not in e["properties"] for e in events))

    def test_reset_clears_demo_state(self):
        recruiter = self.actor("carbon-recruiter")
        job = self.finish(recruiter, self.intake(recruiter, ["cb-banking"]))
        self.api("/carbon/submit", {}, recruiter)
        self.api("/carbon/handoff", {}, self.actor("carbon-payroll"), expected=409)
        us = self.actor("silico-us")
        packet = self.api("/blind-packet", {"profile": "si-shared"}, us, expected=201)
        guest_route = "/guest?" + urlencode({"token": parse_qs(urlsplit(packet["guest_path"]).query)["guest"][0]})
        self.api(guest_route)
        self.api("/bench/reserve", {"profile": "si-shared"}, us)
        self.api("/reset", {}, expected=401)
        self.assertEqual(self.api("/reset", {}, recruiter), {"status": "reset"})
        self.api("/jobs/" + job["id"], token=recruiter, expected=404)
        self.assertEqual(self.api("/carbon", token=recruiter), {
            "stage": "draft", "escalated": False, "payroll": "not sent", "trail": [], "payroll_locked": True})
        self.api(guest_route, expected=404)
        self.api("/bench/handoff", {"profile": "si-shared"}, us, expected=409)
        self.assertEqual(self.api("/events", token=recruiter), [])
        self.assertEqual(self.api("/events", token=us), [])
        fresh = self.finish(recruiter, self.intake(recruiter, ["cb-banking"]))
        self.assertEqual((fresh["ai_cost_usd"], fresh["cache_hits"]), (0.008, 0))

    def raw(self, path, token=None):
        headers = {"Authorization": "Bearer " + token} if token else {}
        try:
            response = urlopen(Request(self.url + "/api" + path, headers=headers), timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers.get("Content-Type"), response.read()

    def test_ai_switch_is_per_client(self):
        fde, carbon, silico = self.actor("fde"), self.actor("carbon-recruiter"), self.actor("silico-us")
        self.api("/fde/ai-switch", {"tenant": "carbon", "enabled": False}, carbon, expected=403)
        self.api("/fde", token=silico, expected=403)
        self.api("/fde/ai-switch", {"tenant": "other", "enabled": False}, fde, expected=400)
        self.api("/fde/ai-switch", {"tenant": "carbon", "enabled": "no"}, fde, expected=400)
        # Warm the cache first, so the switch must also bypass saved AI results.
        self.finish(carbon, self.intake(carbon, ["cb-banking"], "warm"))
        state = self.api("/fde/ai-switch", {"tenant": "carbon", "enabled": False}, fde)
        self.assertEqual(state["ai_enabled"], {"carbon": False, "silico": True})
        self.api("/fde/ai-switch", {"tenant": "carbon", "enabled": False}, fde)  # Repeat: no second event.
        off = self.finish(carbon, self.intake(carbon, ["cb-banking", "cb-partial"]))
        self.assertEqual(off["ai_cost_usd"], 0)
        self.assertEqual(off["cache_hits"], 0)
        for row in off["results"]:
            self.assertEqual((row["needs_review"], row["decision"], row["review_reason"]), (True, "review", "ai_off"))
            self.assertEqual(row["screening_source"], "AI off for this client, sent to manual review")
        on = self.finish(silico, self.intake(silico, ["si-us"]))
        self.assertEqual((on["ai_cost_usd"], on["results"][0]["needs_review"]), (0.008, False))
        toggles = [e for e in self.api("/events", token=carbon) if e["event_name"] == "ai_feature_toggled"]
        self.assertEqual(len(toggles), 1)
        self.assertEqual(toggles[0]["properties"], {"tenant": "carbon", "enabled": False})
        self.assertFalse(any(e["event_name"] == "ai_feature_toggled" for e in self.api("/events", token=silico)))
        self.api("/jobs/" + off["id"] + "/complete-review", {}, carbon, expected=409)
        for profile in ("cb-banking", "cb-partial"):
            self.api("/jobs/" + off["id"] + "/review", {"profile": profile}, carbon)
        self.api("/jobs/" + off["id"] + "/complete-review", {}, carbon)
        self.api("/reset", {}, carbon)
        self.assertEqual(self.api("/fde", token=fde)["ai_enabled"], {"carbon": True, "silico": True})

    def test_simulated_ai_failure_falls_back_to_manual_review(self):
        calls = []

        class Scorer:
            def score(self, staff, profile, evidence):
                calls.append(profile)
                return {"match_score": 0.7, "decision": "shortlist", "screening_source": "local TalentFlow lab"}, 0.01

        self.demo.scoring_adapter = Scorer()
        fde, us = self.actor("fde"), self.actor("silico-us")
        self.finish(us, self.intake(us, ["si-us"], "warm"))
        calls.clear()
        self.assertTrue(self.api("/fde/ai-failure", {"enabled": True}, fde)["simulate_ai_failure"])
        job = self.finish(us, self.intake(us, ["si-shared", "si-us"]))
        self.assertEqual(calls, [])
        self.assertEqual(job["ai_cost_usd"], 0)
        for row in job["results"]:
            self.assertEqual(row["screening_source"], "AI unavailable, sent to manual review")
            self.assertEqual((row["decision"], row["review_reason"]), ("review", "ai_unavailable"))
        for profile in ("si-shared", "si-us"):
            self.api("/jobs/" + job["id"] + "/review", {"profile": profile}, us)
        self.api("/jobs/" + job["id"] + "/complete-review", {}, us)
        events = self.api("/events", token=us)
        fallbacks = [e for e in events if e["event_name"] == "ai_fallback_used"]
        self.assertEqual([e["properties"] for e in fallbacks], [{"reason": "simulated_failure"}] * 2)
        self.assertTrue(any(e["event_name"] == "ai_failure_simulation_toggled" for e in events))
        self.api("/fde/ai-failure", {"enabled": False}, fde)
        again = self.finish(us, self.intake(us, ["si-shared"], "after"))
        self.assertEqual((again["results"][0]["decision"], calls), ("shortlist", ["si-shared"]))

    def test_personal_data_is_masked_before_the_ai(self):
        sent = []

        class Scorer:
            def score(self, staff, profile, evidence):
                sent.append(json.dumps(evidence, ensure_ascii=False))
                return {"match_score": 0.6, "decision": "review", "screening_source": "local TalentFlow lab"}, 0.01

        self.demo.scoring_adapter = Scorer()
        recruiter = self.actor("carbon-recruiter")
        identity = self.demo.cvs["cb-partial"]["identity"]
        view = self.api("/cvs/cb-partial/ai-view", token=recruiter)
        self.assertEqual([page["page"] for page in view["pages"]], [1, 2, 4])
        self.assertEqual(view["masked_by_field"], {"name": 3, "email": 3, "phone": 3})
        self.assertEqual((view["pii_masked_count"], view["unreadable_pages"]), (9, 1))
        self.assertTrue(view["pages"][0]["excerpt"].startswith("[NAME]\n[EMAIL]\n[PHONE]\n"))
        self.finish(recruiter, self.intake(recruiter, ["cb-partial"]))
        events = self.api("/events", token=recruiter)
        masked = [e for e in events if e["event_name"] == "pii_masked"]
        self.assertEqual(masked[0]["properties"], {"pii_masked_count": 9, "masked_by_field": view["masked_by_field"]})
        extracted = [e for e in events if e["event_name"] == "cv_extracted"]
        self.assertEqual(extracted[0]["properties"]["pii_masked_count"], 9)
        for text in (json.dumps(view, ensure_ascii=False), sent[0], json.dumps(events, ensure_ascii=False)):
            for value in identity.values():
                self.assertNotIn(value, text)
            self.assertNotIn("example.invalid", text)
        self.assertIn("[NAME]", sent[0])
        self.api("/cvs/cb-executive/ai-view", token=recruiter, expected=404)
        self.api("/cvs/cb-partial/ai-view", expected=401)

    def test_full_cv_only_for_roles_allowed_to_see_it(self):
        recruiter, executive = self.actor("carbon-recruiter"), self.actor("carbon-executive")
        status, mime, pdf = self.raw("/cvs/cb-banking/pdf", recruiter)
        self.assertEqual((status, mime), (200, "application/pdf"))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(self.raw("/cvs/cb-executive/pdf", recruiter)[0], 404)
        self.assertEqual(self.raw("/cvs/cb-executive/pdf", executive)[0], 200)
        self.assertEqual(self.raw("/cvs/si-us/pdf", recruiter)[0], 404)
        self.assertEqual(self.raw("/cvs/si-us/pdf", self.actor("silico-eu"))[0], 404)
        self.assertEqual(self.raw("/cvs/si-us/pdf", self.actor("silico-us"))[0], 200)
        self.assertEqual(self.raw("/cvs/cb-banking/pdf")[0], 401)
        self.assertEqual(self.raw("/cvs/cb-banking/pdf", self.actor("fde"))[0], 404)
        events = self.api("/events", token=recruiter)
        opened = [e["properties"] for e in events if e["event_name"] == "full_cv_opened"]
        self.assertEqual(opened, [{"role": "recruiter"}, {"role": "executive reviewer"}])
        # The recruiter shares this feed, so it must not reveal executive-band CVs.
        for detail in ("cb-executive", "exec_band", "executive_band", "Executive accounting", "example.invalid"):
            self.assertNotIn(detail, json.dumps(events))

    def test_fde_drawer_holds_switches_and_live_events(self):
        class Drawer(HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth, self.inside = 0, set()

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if self.depth:
                    self.depth += tag == "details"
                    self.inside.add(attrs.get("id"))
                elif attrs.get("id") == "fde-controls":
                    self.depth = 1

            def handle_endtag(self, tag):
                if self.depth and tag == "details":
                    self.depth -= 1

        drawer = Drawer()
        drawer.feed(Path(__file__).with_name("index.html").read_text(encoding="utf-8"))
        self.assertLessEqual({"ai-carbon", "ai-silico", "ai-failure", "events-title", "latest-event", "events",
                              "refresh"}, drawer.inside)

    def test_reset_during_running_job_leaves_state_clean(self):
        recruiter = self.actor("carbon-recruiter")
        job = self.intake(recruiter, ["cb-banking", "cb-partial"])
        self.api("/reset", {}, recruiter)
        time.sleep(0.6)
        self.api("/jobs/" + job["id"], token=recruiter, expected=404)
        self.assertEqual(self.api("/events", token=recruiter), [])
        self.assertEqual(self.demo.cache, {})


if __name__ == "__main__":
    unittest.main()
