"""TalentFlow course simulator with an optional PostgreSQL fixture catalog."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
API_PATHS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
JWT_HEADER = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"


@dataclass(frozen=True)
class Staff:
    tenant: str
    role: str
    pod: str = "internal"


ACTORS = {
    "carbon-recruiter": Staff("carbon", "recruiter"),
    "carbon-branch": Staff("carbon", "branch manager"),
    "carbon-risk": Staff("carbon", "risk reviewer"),
    "carbon-payroll": Staff("carbon", "payroll operator"),
    "carbon-executive": Staff("carbon", "executive reviewer"),
    "silico-us": Staff("silico", "recruiter", "us"),
    "silico-eu": Staff("silico", "recruiter", "eu"),
    # The presenter's role for the FDE controls drawer. It is not in the role menu and sees no CVs.
    "fde": Staff("fde", "fde operator", "all"),
}
TENANTS = ("carbon", "silico")
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_PATTERN = re.compile(r"\+?\d[\d ().-]{7,}\d")
AI_OFF_SOURCE = "AI off for this client, sent to manual review"
AI_UNAVAILABLE_SOURCE = "AI unavailable, sent to manual review"


def mask_text(text, identity, counts):
    """Replace the candidate's name, any email and any phone number with placeholders; count each kind."""
    name = identity.get("name")
    if name:
        text, found = re.subn(re.escape(name), "[NAME]", text, flags=re.IGNORECASE)
        counts["name"] += found
    text, found = EMAIL_PATTERN.subn("[EMAIL]", text)
    counts["email"] += found

    def phone(match):
        # Years such as 2019-2023 have too few digits to count as a phone number.
        if 9 <= sum(char.isdigit() for char in match.group()) <= 15:
            counts["phone"] += 1
            return "[PHONE]"
        return match.group()

    return PHONE_PATTERN.sub(phone, text), counts


def cv(identifier, tenant, pods, page_count, focus, *, executive=False, unreadable=None, evidence=None):
    evidence = evidence or (
        f"Tóm tắt chuyên môn · {focus}. Delivered workflow changes with operations and engineering teams.",
        "Kinh nghiệm dự án · Project delivery. Coordinated acceptance testing and wrote handover notes.",
        "Thiết kế hệ thống · System design. Modelled state transitions and reviewed service contracts.",
        "Kiểm thử · Quality and testing. Created regression cases for duplicate events and retry paths.",
        "Quản lý sự cố · Incident response. Investigated delayed work and improved status reporting.",
        "Dữ liệu · Data modelling. Defined record ownership and verified reconciliation reports.",
        "Tích hợp · Integration design. Added idempotent handoffs and documented recovery behavior.",
        "Vận hành · Operations. Instrumented batch progress, error rates and elapsed time.",
        "Kinh nghiệm cấp cao · Senior technical leadership. Led staged launches and mentored engineers.",
    )
    pages = [None if number == unreadable else line for number, line in enumerate(evidence[:page_count], 1)]
    return {
        "id": identifier, "tenant": tenant, "pods": pods, "pages": pages, "focus": focus,
        "executive": executive, "tier": "exec_band_L9" if executive else "standard", "years": page_count + 2,
        "pod_notes": {"us": "US pod fixture: verify deployment experience.",
                      "eu": "EU pod fixture: verify contract timing."} if identifier == "si-shared" else {},
        "identity": {"name": f"Synthetic Applicant {identifier}", "email": f"{identifier}@example.invalid",
                     "phone": "+84 900 " + "{0:03d} {1:03d}".format(*divmod(int(hashlib.sha256(
                         identifier.encode()).hexdigest(), 16) % 1_000_000, 1000))},
    }


CVS = {
    item["id"]: item for item in (
        cv("cb-banking", "carbon", ("internal",), 7, "Banking systems"),
        cv("cb-partial", "carbon", ("internal",), 4, "Risk operations", unreadable=3),
        cv("cb-executive", "carbon", ("internal",), 9, "Executive accounting", executive=True),
        cv("si-shared", "silico", ("us", "eu"), 9, "Platform engineering"),
        cv("si-us", "silico", ("us",), 7, "Cloud operations"),
        cv("si-eu", "silico", ("eu",), 4, "Data engineering"),
        cv("cb-data-engineer", "carbon", ("internal",), 5, "Data platform engineering", evidence=(
            "Hồ sơ tóm tắt · Professional summary. Kỹ sư dữ liệu với bảy năm kinh nghiệm xây dựng "
            "pipeline và kiểm tra chất lượng dữ liệu. Seven years of experience building data pipelines "
            "and data quality checks. Works with operations teams to define trustworthy reporting metrics.",
            "Kỹ năng · Skills. Sử dụng Python, SQL, PostgreSQL, Airflow và Docker để xây dựng và vận hành "
            "luồng dữ liệu. Uses Python and SQL for transformations, PostgreSQL for storage, and Airflow "
            "for orchestration. Packages development services with Docker.",
            "Dự án đối soát · Reconciliation project. Thiết kế luồng nạp dữ liệu giao dịch theo lô "
            "và kiểm tra số lượng bản ghi khi tải lại. Built an incremental transaction pipeline, "
            "defined duplicate checks, and traced failed rows back to their source.",
            "Vận hành · Operations. Theo dõi độ trễ và lỗi của pipeline, viết runbook để nhóm vận hành "
            "thử lại an toàn. Instrumented latency and failure alerts and documented safe retries, "
            "backfills, and recovery checks.",
            "Phối hợp và học vấn · Collaboration and education. Có bằng cử nhân hệ thống thông tin. "
            "Phối hợp với chuyên viên phân tích và nhóm vận hành để thống nhất tiêu chí nghiệm thu. "
            "Holds a bachelor's degree in information systems and reviews acceptance criteria with business teams.",
        )),
    )
}
BOARDS = [
    ("cb-banking", "ITviec"), ("cb-banking", "TopDev"), ("cb-partial", "LinkedIn"),
    ("cb-executive", "Careers"), ("si-shared", "Bench"), ("si-shared", "LinkedIn"),
    ("si-us", "TopDev"), ("si-eu", "ITviec"), ("cb-data-engineer", "Referral"),
]

LAB_PODS = {"us": "pod_us_saas", "eu": "pod_eu_insurtech"}


class LocalScoringAdapter:
    """Call the local TalentFlow lab with synthetic evidence only."""

    class NoRedirects(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    def __init__(self, port):
        if not 1 <= port <= 65535:
            raise ValueError("Lab port must be between 1 and 65535")
        self.url = f"http://127.0.0.1:{port}/api/v1/ats/requisitions/ingest-evaluate"

    def score(self, staff, profile, evidence):
        carbon = staff.tenant == "carbon"
        tenant = "ten_carbon_bank" if carbon else "ten_silico_vn"
        payload = {
            "tenant_id": tenant,
            "tenant_mode": "hcm_coupled" if carbon else "standalone",
            "caller_role": "recruiter",
            "caller_client_pod_id": LAB_PODS.get(staff.pod),
            "requisition_code": f"DEMO-SCREEN-{uuid4().hex}",
            "jd_text": "Systems engineer with software delivery and operations experience",
            "candidates": [{"candidate_ext_id": profile, "raw_resume_text": "\n".join(page["excerpt"] for page in evidence)}],
        }
        if carbon:
            payload.update(hcm_position_id="POS-CB-0420", hcm_org_unit_id="ORG-CB-D1")
        request = Request(self.url, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json", "X-Tenant-Id": tenant})
        with build_opener(ProxyHandler({}), self.NoRedirects()).open(request, timeout=4) as response:
            row, = json.load(response)["results"]
        if row["candidate_ext_id"] != profile or row["decision"] not in {"shortlist", "review"}:
            raise ValueError("Unexpected lab screening response")
        score = float(row["match_score"])
        cost = float(row["cost_usd"])
        if not 0 <= score <= 1 or not 0 <= cost < float("inf"):
            raise ValueError("Invalid lab metrics")
        return {"match_score": score, "decision": row["decision"], "screening_source": "local TalentFlow lab"}, cost


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Demo:
    def __init__(self, scoring_adapter=None, *, catalog=None, pdf_archive=HERE / "synthetic-cvs.zip"):
        self.secret = secrets.token_bytes(32)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.scoring_adapter = scoring_adapter
        self.cvs, self.boards = (CVS, BOARDS) if catalog is None else catalog
        self.fixture_storage = "built-in" if catalog is None else "postgresql"
        self.pdf_archive = pdf_archive
        self.reset()

    def reset(self):
        """Clear all demo state, as a restart would. The signing key stays so open sessions keep working."""
        with self.lock:
            self.jobs = {}
            self.batch_started = {}
            self.keys = {}
            self.cache = {}
            self.events = []
            self.requisition = {"stage": "draft", "escalated": False, "payroll": "not sent", "trail": []}
            self.approval_started = None
            self.payroll_locked = True
            self.packet = {}
            self.packet_preparations = {}
            self.reservations = {}
            self.placements = {}
            self.erp = {}
            self.ai_enabled = dict.fromkeys(TENANTS, True)
            self.simulate_ai_failure = False
        return {"status": "reset"}

    def token(self, claims):
        encoded = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode().rstrip("=")
        body = f"{JWT_HEADER}.{encoded}"
        sig = hmac.new(self.secret, body.encode(), hashlib.sha256).digest()
        return f"{body}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"

    def claims(self, token, purpose):
        try:
            header, data, supplied = token.split(".")
            signature = hmac.new(self.secret, f"{header}.{data}".encode(), hashlib.sha256).digest()
            expected = base64.urlsafe_b64encode(signature).decode().rstrip("=")
            if header != JWT_HEADER or not hmac.compare_digest(supplied, expected):
                raise ValueError("Invalid signature")
            claims = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
            if claims["aud"] != purpose or claims["exp"] <= time.time():
                raise ValueError("Invalid audience or expiration")
            return claims
        except (ValueError, TypeError, KeyError):
            raise APIError(401, "Expired or invalid demo session")

    def event(self, event_name, ui_trigger, staff, **properties):
        # Callers set all fields from fixed categories or measurements. No input text is logged.
        self.events.append({
            "event_name": event_name, "ui_trigger": ui_trigger,
            "tenant_context": {"tenant": staff.tenant, "pod": staff.pod}, "properties": properties,
        })
        if len(self.events) > 500:
            self.events.pop(0)

    def visible(self, staff, identifier):
        item = self.cvs.get(identifier)
        if (item and item["tenant"] == staff.tenant and staff.pod in item["pods"]
                and (not item["executive"] or staff.role == "executive reviewer")):
            return item
        raise APIError(404, "Sample CV is unavailable in this workspace")

    def fixtures(self, staff):
        rows = []
        for identifier, board in self.boards:
            try:
                item = self.visible(staff, identifier)
            except APIError:
                continue
            rows.append({"id": identifier, "source": board, "pages": len(item["pages"]), "focus": item["focus"]})
        return rows

    def access_note(self, staff):
        # Only the executive reviewer learns that executive-band CVs exist; other roles get an empty object.
        if staff.role != "executive reviewer":
            return {}
        count = sum(1 for item in self.cvs.values() if item["executive"]
                    and item["tenant"] == staff.tenant and staff.pod in item["pods"])
        return {"executive_only_count": count}

    @staticmethod
    def ai_input(item):
        """Build the page text the AI receives: each sample page as printed, with personal data masked.

        Every sample PDF page prints the candidate's name and email above the page text; the phone
        line is included here too. Unreadable pages send nothing.
        """
        identity = item.get("identity") or {}
        header = "\n".join(identity[field] for field in ("name", "email", "phone") if identity.get(field))
        counts = dict.fromkeys(("name", "email", "phone"), 0)
        pages = []
        for number, text in enumerate(item["pages"], 1):
            if text:
                masked, counts = mask_text(f"{header}\n{text}" if header else text, identity, counts)
                pages.append({"page": number, "excerpt": masked})
        return pages, counts

    def ai_view(self, staff, profile):
        item = self.visible(staff, profile)
        pages, counts = self.ai_input(item)
        # Counts only: the masked values themselves never reach the event log.
        self.event("pii_masked", "open what the AI sees", staff,
                   pii_masked_count=sum(counts.values()), masked_by_field=counts)
        return {"pages": pages, "pii_masked_count": sum(counts.values()), "masked_by_field": counts,
                "unreadable_pages": sum(1 for text in item["pages"] if not text)}

    def full_cv(self, staff, profile, job_id=None):
        item = self.visible(staff, profile)  # Same tenant, pod and executive-band rule as screening.
        source = next((board for identifier, board in self.boards if identifier == profile), None)
        try:
            with ZipFile(self.pdf_archive) as archive:
                pdf = archive.read(f"{item['tenant']}/{source}/{profile}.pdf")
        except (OSError, KeyError):
            raise APIError(404, "The sample PDF for this CV is unavailable")
        if job_id is not None:
            job = self.job(staff, job_id)
            result = next((row for row in job["results"] if row["id"] == profile), None)
            if result is None:
                raise APIError(404, "Candidate is unavailable in this intake job")
            result["pdf_requested"] = True
        # No CV id or tier: recruiters share this events feed and must not learn executive-band CVs exist.
        self.event("full_cv_opened", "open full CV", staff, role=staff.role)
        return pdf

    @staticmethod
    def fde_only(staff):
        if staff.role != "fde operator":
            raise APIError(403, "Only the FDE controls can change AI settings")

    def fde_state(self, staff):
        self.fde_only(staff)
        return {"ai_enabled": dict(self.ai_enabled), "simulate_ai_failure": self.simulate_ai_failure}

    def set_ai_switch(self, staff, tenant, enabled):
        self.fde_only(staff)
        if tenant not in TENANTS or type(enabled) is not bool:
            raise APIError(400, "Choose carbon or silico and a true or false setting")
        if self.ai_enabled[tenant] != enabled:
            self.ai_enabled[tenant] = enabled
            # Logged in the client's own context so that client's events panel shows it.
            self.event("ai_feature_toggled", "FDE controls", Staff(tenant, staff.role, "all"),
                       tenant=tenant, enabled=enabled)
        return self.fde_state(staff)

    def set_ai_failure(self, staff, enabled):
        self.fde_only(staff)
        if type(enabled) is not bool:
            raise APIError(400, "Expected a true or false setting")
        if self.simulate_ai_failure != enabled:
            self.simulate_ai_failure = enabled
            for tenant in TENANTS:
                self.event("ai_failure_simulation_toggled", "FDE controls", Staff(tenant, staff.role, "all"),
                           enabled=enabled)
        return self.fde_state(staff)

    @staticmethod
    def scope(staff):
        return staff.tenant, staff.pod, staff.role

    def queue(self, staff, key, selected):
        if not isinstance(key, str) or not key.isascii() or not 1 <= len(key) <= 80:
            raise APIError(400, "A short ASCII Idempotency-Key is required")
        if (not isinstance(selected, list) or not 1 <= len(selected) <= 150
                or not all(isinstance(value, str) for value in selected)):
            raise APIError(400, "Select one or more sample profiles, up to 150")
        for identifier in selected:
            self.visible(staff, identifier)
        scope_key = self.scope(staff), key
        fingerprint = tuple(sorted(selected))
        prior = self.keys.get(scope_key)
        if prior:
            if prior[0] != fingerprint:
                raise APIError(409, "Use a new intake key for a changed selection")
            self.event("batch_reused", "retry intake", staff)
            return self.jobs[prior[1]]
        identifier = uuid4().hex
        started = time.monotonic()
        rows = list(dict.fromkeys(selected))
        self.jobs[identifier] = {"id": identifier, "scope": self.scope(staff), "status": "queued", "results": [],
                                 "duplicates": len(selected) - len(rows),
                                 # Sum of the token_cost_usd / cache_hit values logged in cv_extracted events.
                                 "ai_cost_usd": 0, "cache_hits": 0, "ai_cost_mock": self.scoring_adapter is None}
        self.keys[scope_key] = fingerprint, identifier
        self.batch_started[identifier] = started
        self.event("batch_queued", "queue CVs", staff, cv_count=len(rows), duplicate_count=len(selected) - len(rows))
        self.pool.submit(self.run_job, identifier, staff, rows, started)
        return self.jobs[identifier]

    def run_job(self, identifier, staff, rows, start):
        # Simulate an out-of-request worker so polling sees a real queued job.
        time.sleep(0.35)
        with self.lock:
            job = self.jobs.get(identifier)
        if job is None:
            return  # The demo was reset while this job waited.
        for profile in rows:
            item = self.visible(staff, profile)
            fingerprint = hashlib.sha256(json.dumps(item["pages"]).encode()).hexdigest()
            cache_key = self.scope(staff), profile, fingerprint, "parser-v1"
            with self.lock:
                ai_on = self.ai_enabled[staff.tenant]
                failing = self.simulate_ai_failure
                # Saved results are AI output: skip them when the AI is off or its failure is being shown.
                cached = self.cache.get(cache_key) if ai_on and not failing else None
            hit = cached is not None
            cost = 0
            fallback = None
            masked_count = 0
            if hit:
                row = cached
            else:
                evidence = [{"page": i, "excerpt": text} for i, text in enumerate(item["pages"], 1) if text]
                row = {
                    "id": profile, "focus": item["focus"], "years": item["years"],
                    "evidence": evidence, "needs_review": len(evidence) != len(item["pages"]),
                    "private_note": item["pod_notes"].get(staff.pod),
                }
                row["review_reason"] = "unreadable_page" if row["needs_review"] else None
                if not ai_on:
                    row.update(needs_review=True, decision="review", review_reason="ai_off",
                               screening_source=AI_OFF_SOURCE)
                else:
                    # The AI receives only the masked page text, never the identity fields.
                    ai_pages, masked = self.ai_input(item)
                    masked_count = sum(masked.values())
                    try:
                        if failing:
                            raise OSError("Simulated AI failure")
                        if self.scoring_adapter is not None:
                            recommendation, cost = self.scoring_adapter.score(staff, profile, ai_pages)
                            row.update(recommendation)
                            if row["needs_review"]:
                                row["decision"] = "review"
                        else:
                            cost = 0.008
                    except (OSError, ValueError, KeyError, TypeError):
                        fallback = "simulated_failure" if failing else "lab_unavailable"
                        cost = 0
                        row.update(needs_review=True, decision="review", review_reason="ai_unavailable",
                                   screening_source=AI_UNAVAILABLE_SOURCE)
            with self.lock:
                if self.jobs.get(identifier) is not job:
                    return  # The demo was reset mid-job; keep the cleared state clean.
                if not hit and ai_on and fallback is None:
                    self.cache[cache_key] = row
                job["results"].append(dict(row, reviewed=False))
                job["ai_cost_usd"] = round(job["ai_cost_usd"] + cost, 6)
                job["cache_hits"] += hit
                self.event("cv_extracted", "background worker", staff, cache_hit=hit,
                           token_cost_usd=cost, page_count=len(item["pages"]),
                           lab_unavailable=fallback is not None, ai_enabled=ai_on, pii_masked_count=masked_count)
                if fallback:
                    self.event("ai_fallback_used", "background worker", staff, reason=fallback)
        with self.lock:
            if self.jobs.get(identifier) is not job:
                return
            job["status"] = "complete"
            seconds = time.monotonic() - start
            self.event("batch_completed", "background worker", staff, duration_sec=round(seconds, 3),
                       latency_ms=round(seconds * 1000))

    def job(self, staff, identifier):
        job = self.jobs.get(identifier)
        if job is None or job["scope"] != self.scope(staff):
            raise APIError(404, "Intake job not found")
        return job

    def filter_job(self, staff, job, minimum):
        if type(minimum) is not int or not 0 <= minimum <= 40:
            raise APIError(400, "Years must be a whole number from 0 to 40")
        if job["status"] != "complete":
            raise APIError(409, "Wait for CV extraction to complete")
        start = time.monotonic()
        results = [row for row in job["results"] if row["years"] >= minimum or row["needs_review"]]
        self.event("filter_applied", "filter by experience", staff, cache_hit=True,
                   token_cost_usd=0, latency_ms=round((time.monotonic() - start) * 1000, 3))
        return results

    def review(self, staff, job, profile):
        row = next((candidate for candidate in job["results"] if candidate["id"] == profile), None)
        if row is None:
            raise APIError(404, "Candidate is unavailable in this intake job")
        if not row["reviewed"]:
            row["reviewed"] = True
            self.event("candidate_reviewed", "record recruiter review", staff, partial_parse=row["needs_review"],
                       pdf_requested_before_review=row.get("pdf_requested", False))
        return job

    def complete_screening(self, staff, job):
        if job["status"] != "complete" or any(row["needs_review"] and not row["reviewed"] for row in job["results"]):
            raise APIError(409, "Finish screening and record review of flagged CVs first")
        if "review_duration_sec" not in job:
            elapsed = round(time.monotonic() - self.batch_started.pop(job["id"]), 3)
            job["review_duration_sec"] = elapsed
            self.event("screening_stage_completed", "confirm screening review", staff,
                       duration_sec=elapsed, cv_count=len(job["results"]))
        return {"duration_sec": job["review_duration_sec"]}

    def carbon_step(self, staff, action):
        if staff.tenant != "carbon":
            raise APIError(403, "This workflow is for Carbon Bank staff")
        state = self.requisition
        before = {key: value for key, value in state.items() if key != "trail"}, self.payroll_locked
        transitions = {
            "submit": ("recruiter", "draft", "awaiting branch"),
            "branch": ("branch manager", "awaiting branch", "branch approved"),
            "offer": ("recruiter", "branch approved", "offer issued"),
            "risk": ("risk reviewer", "offer issued", "risk cleared"),
            "onboard": ("recruiter", "risk cleared", "ready for payroll"),
        }
        if action in transitions:
            role, expected, updated = transitions[action]
            if staff.role != role:
                raise APIError(403, f"Switch to the {role} demo role")
            if state["stage"] != expected:
                raise APIError(409, f"Requisition must be {expected} first")
            state["stage"] = updated
            if action == "submit":
                self.approval_started = time.monotonic()
        elif action == "escalate":
            if staff.role != "recruiter" or state["stage"] not in {"awaiting branch", "branch approved"}:
                raise APIError(409, "Recruiters can flag an exception before offer")
            state["escalated"] = True
        elif action in {"handoff", "unlock"}:
            if staff.role != "payroll operator":
                raise APIError(403, "Switch to the payroll operator")
            if action == "unlock":
                self.payroll_locked = False
                if state["payroll"] == "held":
                    state["payroll"] = "acknowledged"
            elif state["stage"] != "ready for payroll":
                raise APIError(409, "Finish risk review and onboarding first")
            elif state["payroll"] == "not sent":
                state["payroll"] = "held" if self.payroll_locked else "acknowledged"
                state["payroll_reference"] = uuid4().hex[:12]
        else:
            raise APIError(404, "Unknown approval action")
        if ({key: value for key, value in state.items() if key != "trail"}, self.payroll_locked) != before:
            # Only steps that changed the requisition join the trail; repeats and rejected calls do not.
            state["trail"].append({"action": action, "role": staff.role,
                                   "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        elapsed =None if self.approval_started is None else round(time.monotonic() - self.approval_started, 3)
        self.event("carbon_step", "approval workbench", staff, action=action, stage=state["stage"],
                   payroll=state["payroll"], duration_sec=elapsed)
        return dict(state, payroll_locked=self.payroll_locked)

    def start_packet(self, staff, profile):
        self.silico_only(staff)
        self.visible(staff, profile)
        preparation = uuid4().hex
        self.packet_preparations[preparation] = {
            "scope": self.scope(staff), "profile": profile, "started": time.monotonic(), "generated": False,
        }
        return {"preparation": preparation}

    def packet_preparation(self, staff, preparation):
        self.silico_only(staff)
        entry = self.packet_preparations.get(preparation) if isinstance(preparation, str) else None
        if entry is None or entry["scope"] != self.scope(staff):
            raise APIError(404, "Packet preparation is unavailable in this workspace")
        return entry

    def complete_packet(self, staff, preparation):
        entry = self.packet_preparation(staff, preparation)
        if not entry["generated"]:
            raise APIError(409, "Generate and inspect the blind packet first")
        if "duration_sec" not in entry:
            entry["duration_sec"] = round(time.monotonic() - entry["started"], 3)
            self.event("packet_preparation_completed", "confirm packet ready", staff,
                       duration_sec=entry["duration_sec"])
        return {"duration_sec": entry["duration_sec"]}

    def blind_packet(self, staff, profile, preparation=None):
        started = time.monotonic()
        self.silico_only(staff)
        item = self.visible(staff, profile)
        entry = self.packet_preparation(staff, preparation) if preparation is not None else None
        if entry is not None and entry["profile"] != profile:
            raise APIError(409, "Start a new preparation for the changed profile")
        packet_id = uuid4().hex
        counts = dict.fromkeys(("name", "email", "phone"), 0)
        self.packet[packet_id] = staff, {
            "brand": "Silico · Blind technical shortlist",
            "profile": "Candidate A", "focus": item["focus"], "experience_years": item["years"],
            "evidence": [mask_text(line, item.get("identity") or {}, counts)[0]
                         for line in item["pages"] if line],
        }
        token = self.token({"aud": "guest", "scope": "redacted:read", "id": packet_id, "tenant": staff.tenant,
                            "pod": staff.pod, "exp": int(time.time()) + 300})
        self.event("blind_packet_created", "create blind CV", staff,
                   duration_sec=round(time.monotonic() - started, 6), raw_identity_fields=0,
                   masked_by_field=counts)
        if entry is not None:
            entry["generated"] = True
        return {"preview": self.packet[packet_id][1], "guest_path": f"/?guest={token}", "expires_in_sec": 300}

    def read_packet(self, token):
        claims = self.claims(token, "guest")
        packet = self.packet.get(claims.get("id"))
        if not packet or claims.get("scope") != "redacted:read":
            raise APIError(404, "Guest packet unavailable")
        staff, projection = packet
        if (claims.get("tenant"), claims.get("pod")) != (staff.tenant, staff.pod):
            raise APIError(404, "Guest packet unavailable")
        self.event("guest_packet_viewed", "open guest link", staff, raw_identity_fields=0)
        return projection

    @staticmethod
    def silico_only(staff):
        if staff.tenant != "silico" or staff.role != "recruiter":
            raise APIError(403, "Switch to a Silico recruiter")

    def bench_step(self, staff, action, profile):
        self.silico_only(staff)
        self.visible(staff, profile)
        placed = self.placements.get(profile)
        if action == "roll-offs":
            if placed:
                return {"status": "confirmed placement", "simulator": "Bench ERP"}
            days = {"si-shared": 5, "si-us": 12, "si-eu": 8}[profile]
            return {"available_in_days": days, "simulator": "Bench ERP"}
        if action not in {"reserve", "handoff"}:
            raise APIError(404, "Unknown Bench ERP action")
        if placed and placed != staff.pod:
            self.event("pod_collision_blocked", "check confirmed placement", staff, collision_blocks=1)
            raise APIError(409, "This candidate has a confirmed placement and is unavailable")
        key = staff.pod, profile
        if action == "reserve":
            self.reservations[key] = True
            self.event("pod_reserved", "tentative reservation", staff, collision_blocks=0)
            return {"status": "tentative in this pod"}
        if key not in self.reservations:
            raise APIError(409, "Reserve this sample profile first")
        if key not in self.erp:
            self.placements[profile] = staff.pod
            self.erp[key] = {"status": "placement acknowledged", "simulator": "Bench ERP",
                             "reference": uuid4().hex[:12]}
            self.event("bench_handoff", "confirm placement in Bench ERP", staff, acknowledged=True)
        return self.erp[key]


class Handler(BaseHTTPRequestHandler):
    demo = None

    def log_message(self, *_):
        # Guest URLs and request parameters stay out of process logs.
        return

    def reply(self, status, value, mime="application/json"):
        raw = json.dumps(value, ensure_ascii=False).encode() if mime == "application/json" else value
        self.send_response(status)
        if mime == "application/pdf":
            self.send_header("Content-Type", mime)
            self.send_header("Content-Disposition", 'inline; filename="sample-cv.pdf"')
        else:
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        length = int(self.headers.get("Content-Length", 0))
        if not 0 <= length <= 16384:
            raise APIError(413, "Request exceeds the local demo limit")
        value = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(value, dict):
            raise APIError(400, "Expected a JSON object")
        return value

    def dispatch(self, method):
        path = urlsplit(self.path)
        demo = self.demo
        try:
            if method == "GET" and path.path in API_PATHS:
                file, mime = API_PATHS[path.path]
                self.reply(200, (HERE / file).read_bytes(), mime)
                return
            if method == "GET" and path.path == "/api/health":
                self.reply(200, {"status": "ok", "runtime": "local mock backend",
                                 "fixture_storage": demo.fixture_storage})
                return
            body = self.body() if method == "POST" else {}
            parts = path.path.strip("/").split("/")
            with demo.lock:
                status, result = self.api(method, parts, body, parse_qs(path.query))
                result = deepcopy(result)
            self.reply(status, result, "application/pdf" if isinstance(result, bytes) else "application/json")
        except APIError as exc:
            self.reply(exc.status, {"error": str(exc)})
        except (ValueError, TypeError):
            self.reply(400, {"error": "Invalid request"})

    def api(self, method, parts, body, query):
        demo = self.demo
        if method == "POST" and parts == ["api", "session"]:
            name = body.get("actor")
            if not isinstance(name, str) or name not in ACTORS:
                raise APIError(400, "Unknown demo role")
            actor = ACTORS[name]
            return 200, {"token": demo.token({"aud": "staff", "sub": name, "exp": int(time.time()) + 3600}),
                         "tenant": actor.tenant, "role": actor.role, "pod": actor.pod}
        if method == "GET" and parts == ["api", "guest"]:
            return 200, demo.read_packet(query.get("token", [""])[0])
        header = self.headers.get("Authorization", "")
        claims = demo.claims(header.removeprefix("Bearer "), "staff")
        staff = ACTORS[claims["sub"]]
        if method == "GET":
            if parts == ["api", "fixtures"]:
                return 200, demo.fixtures(staff)
            if parts == ["api", "fixtures", "access-note"]:
                return 200, demo.access_note(staff)
            if parts == ["api", "events"]:
                # FDE control events apply to every pod of a client, so they carry pod "all".
                contexts = ({"tenant": staff.tenant, "pod": staff.pod}, {"tenant": staff.tenant, "pod": "all"})
                return 200, [event for event in demo.events if event["tenant_context"] in contexts][-80:]
            if parts == ["api", "fde"]:
                return 200, demo.fde_state(staff)
            if len(parts) == 4 and parts[:2] == ["api", "cvs"] and parts[3] == "ai-view":
                return 200, demo.ai_view(staff, parts[2])
            if len(parts) == 4 and parts[:2] == ["api", "cvs"] and parts[3] == "pdf":
                return 200, demo.full_cv(staff, parts[2], query.get("job", [None])[0])
            if parts == ["api", "carbon"] and staff.tenant == "carbon":
                return 200, dict(demo.requisition, payroll_locked=demo.payroll_locked)
            if len(parts) == 3 and parts[:2] == ["api", "jobs"]:
                return 200, demo.job(staff, parts[2])
        elif method == "POST":
            if parts == ["api", "reset"]:
                return 200, demo.reset()
            if parts == ["api", "fde", "ai-switch"]:
                return 200, demo.set_ai_switch(staff, body.get("tenant"), body.get("enabled"))
            if parts == ["api", "fde", "ai-failure"]:
                return 200, demo.set_ai_failure(staff, body.get("enabled"))
            if parts == ["api", "batches"]:
                return 202, demo.queue(staff, self.headers.get("Idempotency-Key"), body.get("selected"))
            if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] == "filter":
                return 200, demo.filter_job(staff, demo.job(staff, parts[2]), body.get("minimum_years"))
            if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] == "review":
                return 200, demo.review(staff, demo.job(staff, parts[2]), body.get("profile"))
            if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] == "complete-review":
                return 200, demo.complete_screening(staff, demo.job(staff, parts[2]))
            if len(parts) == 3 and parts[:2] == ["api", "carbon"]:
                return 200, demo.carbon_step(staff, parts[2])
            if parts == ["api", "blind-packet"]:
                return 201, demo.blind_packet(staff, body.get("profile"), body.get("preparation"))
            if parts == ["api", "blind-packet", "start"]:
                return 201, demo.start_packet(staff, body.get("profile"))
            if parts == ["api", "blind-packet", "complete"]:
                return 200, demo.complete_packet(staff, body.get("preparation"))
            if len(parts) == 3 and parts[:2] == ["api", "bench"]:
                return 200, demo.bench_step(staff, parts[2], body.get("profile"))
        raise APIError(404, "Unknown demo route")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


def create_server(port, demo, host="127.0.0.1"):
    class DemoHandler(Handler):
        pass

    DemoHandler.demo = demo
    return ThreadingHTTPServer((host, port), DemoHandler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", default="127.0.0.1", help="Listen address inside the runtime")
    parser.add_argument("--lab-screening-port", type=int, help="Optional port for the TalentFlow lab on loopback")
    args = parser.parse_args()
    scorer = None if args.lab_screening_port is None else LocalScoringAdapter(args.lab_screening_port)
    catalog = None
    if dsn := os.environ.get("TALENTFLOW_DEMO_DATABASE_URL"):
        from fixture_database import load_catalog

        catalog = load_catalog(dsn, CVS, BOARDS, HERE / "synthetic-cvs.zip")
    demo = Demo(scorer, catalog=catalog)
    with create_server(args.port, demo, args.host) as server:
        print(f"TalentFlow Week 3 demo: http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            demo.pool.shutdown()


if __name__ == "__main__":
    main()
