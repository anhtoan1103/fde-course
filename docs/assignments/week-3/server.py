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
import secrets
import threading
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4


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
}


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
        "identity": {"name": f"Synthetic Applicant {identifier}", "email": f"{identifier}@example.invalid"},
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
    def __init__(self, scoring_adapter=None, *, catalog=None):
        self.secret = secrets.token_bytes(32)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.scoring_adapter = scoring_adapter
        self.cvs, self.boards = (CVS, BOARDS) if catalog is None else catalog
        self.fixture_storage = "built-in" if catalog is None else "postgresql"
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
                cached = self.cache.get(cache_key)
            hit = cached is not None
            cost = 0
            lab_failed = False
            if hit:
                row = cached
            else:
                evidence = [{"page": i, "excerpt": text} for i, text in enumerate(item["pages"], 1) if text]
                row = {
                    "id": profile, "focus": item["focus"], "years": item["years"],
                    "evidence": evidence, "needs_review": len(evidence) != len(item["pages"]),
                    "private_note": item["pod_notes"].get(staff.pod),
                }
                if self.scoring_adapter is not None:
                    try:
                        recommendation, cost = self.scoring_adapter.score(staff, profile, evidence)
                        row.update(recommendation)
                        if row["needs_review"]:
                            row["decision"] = "review"
                    except (OSError, ValueError, KeyError, TypeError):
                        lab_failed = True
                        row.update(needs_review=True, decision="review",
                                   screening_source="lab unavailable · manual review")
                else:
                    cost = 0.008
            with self.lock:
                if self.jobs.get(identifier) is not job:
                    return  # The demo was reset mid-job; keep the cleared state clean.
                if not hit and not lab_failed:
                    self.cache[cache_key] = row
                job["results"].append(dict(row, reviewed=False))
                job["ai_cost_usd"] = round(job["ai_cost_usd"] + cost, 6)
                job["cache_hits"] += hit
                self.event("cv_extracted", "background worker", staff, cache_hit=hit,
                           token_cost_usd=cost, page_count=len(item["pages"]), lab_unavailable=lab_failed)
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
            self.event("candidate_reviewed", "record recruiter review", staff, partial_parse=row["needs_review"])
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
        self.packet[packet_id] = staff, {
            "brand": "Silico · Blind technical shortlist",
            "profile": "Candidate A", "focus": item["focus"], "experience_years": item["years"],
            "evidence": [line for line in item["pages"] if line],
        }
        token = self.token({"aud": "guest", "scope": "redacted:read", "id": packet_id, "tenant": staff.tenant,
                            "pod": staff.pod, "exp": int(time.time()) + 300})
        self.event("blind_packet_created", "create blind CV", staff,
                   duration_sec=round(time.monotonic() - started, 6), raw_identity_fields=0)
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
            self.reply(status, result)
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
                context = {"tenant": staff.tenant, "pod": staff.pod}
                return 200, [event for event in demo.events if event["tenant_context"] == context][-80:]
            if parts == ["api", "carbon"] and staff.tenant == "carbon":
                return 200, dict(demo.requisition, payroll_locked=demo.payroll_locked)
            if len(parts) == 3 and parts[:2] == ["api", "jobs"]:
                return 200, demo.job(staff, parts[2])
        elif method == "POST":
            if parts == ["api", "reset"]:
                return 200, demo.reset()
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
