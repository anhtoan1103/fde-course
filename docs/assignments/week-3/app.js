"use strict";

const byId = (id) => document.getElementById(id);
const guest = new URLSearchParams(location.search).get("guest");
const state = { token: "", tenant: "", actor: "", carbonNext: null, job: null, lastIntake: null, preparation: null, session: 0 };

const carbonSteps = {
  draft: ["submit", "carbon-recruiter", "Submit requisition", "Start the requisition as a recruiter."],
  "awaiting branch": ["branch", "carbon-branch", "Approve requisition", "The branch manager must approve before recruiting can issue an offer."],
  "branch approved": ["offer", "carbon-recruiter", "Record issued offer", "The recruiter can now record the offer."],
  "offer issued": ["risk", "carbon-risk", "Clear risk review", "The risk reviewer clears the offer before onboarding."],
  "risk cleared": ["onboard", "carbon-recruiter", "Mark ready for payroll", "The recruiter marks onboarding ready for payroll."],
  "ready for payroll": ["handoff", "carbon-payroll", "Send to mock payroll", "Send the handoff. The mock payroll lock will hold it if the lock is on."],
};
const trailLabels = {
  submit: "submitted the requisition",
  branch: "approved",
  offer: "recorded the issued offer",
  risk: "cleared",
  onboard: "marked ready for payroll",
  escalate: "flagged an early risk escalation",
  handoff: "sent the payroll handoff",
  unlock: "lifted the mock payroll lock",
};
const screeningHint = "Sample CVs are already imported. Select them and start screening.";
const reviewReasons = {
  ai_off: "AI off for this client · needs manual review",
  ai_unavailable: "AI unavailable · needs manual review",
  unreadable_page: "Unreadable page · needs manual review",
};
const releasePayroll = ["unlock", "carbon-payroll", "Lift mock payroll lock", "The handoff is held. Lift the lock to acknowledge it under the same reference."];

function usd(value) {
  return value === 0 ? "$0.00" : "$" + value.toFixed(3);
}

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function node(name, text, className) {
  const element = document.createElement(name);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function api(path, { body, key, authenticate = true, token = state.token } = {}) {
  const headers = {};
  if (authenticate && token) headers.Authorization = "Bearer " + token;
  if (key) headers["Idempotency-Key"] = key;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch("/api" + path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function message(text, error = false) {
  byId("message").textContent = text;
  byId("message").dataset.error = String(error);
}

function action(button, fn) {
  button.addEventListener("click", async (event) => {
    event.preventDefault();
    button.disabled = true;
    try { await fn(); }
    catch (error) { message(error.message, true); }
    finally { button.disabled = false; }
  });
}

function showView(view) {
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    byId(button.dataset.view).hidden = button.dataset.view !== view;
  }
}

async function openWorkflow(view) {
  if (view !== "screening" && state.tenant !== view) {
    byId("actor").value = view === "carbon" ? "carbon-recruiter" : "silico-us";
    await selectRole();
    if (state.tenant !== view) return;
  }
  showView(view);
}

function setOutcome(id, text) {
  const element = byId(id);
  element.textContent = text;
  element.hidden = false;
}

async function refreshEvents() {
  const session = state.session;
  const events = await api("/events");
  if (session !== state.session) return;
  const latest = events.at(-1);
  byId("latest-event").textContent = latest ? JSON.stringify(latest) : "Run a demo step to see its JSON here.";
  byId("events").textContent = JSON.stringify(events.slice().reverse(), null, 2);
  return events;
}

async function refreshCarbon() {
  if (state.tenant !== "carbon") {
    setOutcome("carbon-state", "Select a Carbon Bank demo role to work on this requisition.");
    byId("carbon-actions").hidden = true;
    byId("carbon-trail").hidden = true;
    byId("carbon-continue").hidden = true;
    state.carbonNext = null;
    return;
  }
  byId("carbon-actions").hidden = false;
  const row = await api("/carbon");
  carbonState(row);
}

function carbonState(row) {
  const escalation = row.escalated ? " · Early exception flagged" : "";
  const reference = row.payroll_reference ? " · Handoff " + row.payroll_reference : "";
  setOutcome("carbon-state", "Requisition: " + row.stage + escalation +
    " · Payroll: " + row.payroll + " · Mock lock: " + (row.payroll_locked ? "on" : "off") + reference);
  const trail = row.trail || [];
  byId("carbon-trail").replaceChildren(...trail.map(step =>
    node("li", "✓ " + capitalize(step.role) + " " + (trailLabels[step.action] || step.action) + " · " + clock(step.at))));
  byId("carbon-trail").hidden = trail.length === 0;
  const next = row.payroll === "acknowledged" ? null : row.payroll === "held" ? releasePayroll : carbonSteps[row.stage];
  state.carbonNext = next;
  const button = byId("carbon-continue");
  button.hidden = !next;
  if (!next) {
    setOutcome("carbon-next", "Demo complete. The mock payroll handoff was acknowledged.");
    return;
  }
  const [, actor, label, instruction] = next;
  setOutcome("carbon-next", instruction);
  const roleName = byId("actor").querySelector(`option[value="${actor}"]`).text.split(" · ")[1];
  button.textContent = state.actor === actor ? label : "Switch to " + roleName;
}

async function applyCarbonStep(step) {
  carbonState(await api("/carbon/" + step, { body: {} }));
  message("Carbon workflow updated.");
  await refreshEvents();
}

async function selectRole() {
  const selector = byId("actor");
  selector.disabled = true;
  const navButtons = document.querySelectorAll("[data-view]");
  for (const button of navButtons) button.disabled = true;
  byId("queue").disabled = true;
  const actorId = selector.value;
  const session = ++state.session;
  try {
    const actor = await api("/session", { body: { actor: actorId }, authenticate: false });
    state.token = actor.token;
    state.tenant = actor.tenant;
    state.actor = actorId;
    state.lastIntake = null;
    state.job = null;
    byId("retry").disabled = true;
    byId("apply-filter").disabled = true;
    byId("filter").hidden = true;
    byId("screening-review").hidden = true;
    setOutcome("screening-next", screeningHint);
    resetPacket();
    for (const id of ["bench-state", "job", "ai-cost", "access-note"]) byId(id).hidden = true;
    byId("results").replaceChildren();
    const fixtures = await api("/fixtures");
    if (session !== state.session) return;
    const checkboxes = fixtures.map((row, index) => {
      const label = node("label");
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.name = "fixture";
      checkbox.value = row.id;
      checkbox.checked = index < 3;
      label.append(checkbox, document.createTextNode(row.focus + " · " + row.source + " · " + row.pages + " pages"));
      return label;
    });
    byId("fixtures").replaceChildren(...checkboxes);
    const note = await api("/fixtures/access-note");
    if (session !== state.session) return;
    if (note.executive_only_count) {
      const count = note.executive_only_count;
      setOutcome("access-note", count + " executive-band CV" + (count === 1 ? "" : "s") +
        " visible to your role only (recruiters can't see " + (count === 1 ? "it" : "them") + ")");
    }
    byId("queue").disabled = fixtures.length === 0;
    const profiles = new Map(fixtures.map((row) => [row.id, row.focus]));
    byId("profile").replaceChildren(...Array.from(profiles, ([id, title]) => new Option(title, id)));
    const active = document.querySelector('[data-view][aria-current="page"]');
    if (active.dataset.view !== "screening" && active.dataset.view !== state.tenant) showView("screening");
    await refreshCarbon();
    await refreshEvents();
    message(actor.tenant + " · " + actor.role + " · " + actor.pod + " workspace");
  } catch (error) {
    message(error.message, true);
  } finally {
    selector.disabled = false;
    for (const button of navButtons) button.disabled = false;
  }
}

function showResults(results) {
  byId("results").replaceChildren(...results.map((row) => {
    const card = node("article", undefined, "result");
    const heading = row.focus + " · " + row.years + " years";
    const status = row.reviewed ? "Recruiter review recorded"
      : row.needs_review ? reviewReasons[row.review_reason] || reviewReasons.unreadable_page : "All sample pages read";
    card.append(node("strong", heading), node("p", status));
    if (row.screening_source) {
      const score = Number.isFinite(row.match_score) ? " · score " + row.match_score : "";
      card.append(node("p", row.screening_source + score + " · " + row.decision));
    }
    if (row.private_note) card.append(node("p", "Private pod note: " + row.private_note));
    const evidence = node("details");
    evidence.append(node("summary", "Page evidence (" + row.evidence.length + ")"));
    const list = node("ul");
    for (const page of row.evidence) list.append(node("li", "Page " + page.page + " · " + page.excerpt));
    evidence.append(list);
    card.append(evidence, aiView(row.id));
    const buttons = node("div", undefined, "actions");
    const fullCv = node("button", "Open full CV", "secondary");
    fullCv.type = "button";
    action(fullCv, () => openFullCv(row.id));
    buttons.append(fullCv);
    if (!row.reviewed) {
      const review = node("button", "Record recruiter review", "secondary");
      review.type = "button";
      action(review, async () => {
        const job = await api("/jobs/" + state.job + "/review", { body: { profile: row.id } });
        showResults(job.results);
        updateScreeningReview(job);
        message("Recruiter review recorded.");
        await refreshEvents();
      });
      buttons.append(review);
    }
    card.append(buttons);
    return card;
  }));
}

// "What the AI sees": loads the masked page text the first time the section is opened.
function aiView(profile) {
  const details = node("details");
  details.append(node("summary", "What the AI sees"));
  details.addEventListener("toggle", async () => {
    if (!details.open || details.dataset.loaded) return;
    details.dataset.loaded = "true";
    try {
      const view = await api("/cvs/" + encodeURIComponent(profile) + "/ai-view");
      const fields = Object.entries(view.masked_by_field).filter(([, count]) => count > 0).map(([field]) => field);
      const note = view.pii_masked_count + " personal detail" + (view.pii_masked_count === 1 ? "" : "s") +
        " masked before the AI" + (fields.length ? " (" + fields.join(", ") + ")" : "") +
        (view.unreadable_pages ? " · " + view.unreadable_pages + " unreadable page(s) not sent" : "");
      const list = node("ul");
      for (const page of view.pages) list.append(node("li", "Page " + page.page + " · " + page.excerpt.replaceAll("\n", " · ")));
      details.append(node("p", note), list);
      await refreshEvents();
    } catch (error) {
      delete details.dataset.loaded;
      message(error.message, true);
    }
  });
  return details;
}

async function openFullCv(profile) {
  // Open the tab during the click so pop-up blockers allow it, then load the PDF the server allowed.
  const tab = window.open("", "_blank");
  try {
    const response = await fetch("/api/cvs/" + encodeURIComponent(profile) + "/pdf?job=" + encodeURIComponent(state.job),
      { headers: { Authorization: "Bearer " + state.token } });
    if (!response.ok) throw new Error((await response.json()).error || "The full CV is unavailable.");
    const url = URL.createObjectURL(await response.blob());
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    if (tab) tab.location.href = url;
    else if (!window.open(url, "_blank")) {
      message("The browser blocked the new tab. Allow pop-ups for this page, then open the full CV again.", true);
      return;
    }
    message("Full CV opened. Only roles allowed to see this CV can open it.");
  } catch (error) {
    if (tab) tab.close();
    throw error;
  } finally {
    await refreshEvents();
  }
}

// FDE controls: the drawer's switches use the presenter's own FDE session, not the selected demo role.
async function fdeApi(path, body) {
  const session = await api("/session", { body: { actor: "fde" }, authenticate: false });
  return api(path, { body, token: session.token });
}

function showFde(settings) {
  byId("ai-carbon").checked = settings.ai_enabled.carbon;
  byId("ai-silico").checked = settings.ai_enabled.silico;
  byId("ai-failure").checked = settings.simulate_ai_failure;
}

async function refreshFde() {
  showFde(await fdeApi("/fde"));
}

function fdeSwitch(input, path, body, describe) {
  input.addEventListener("change", async () => {
    input.disabled = true;
    try {
      showFde(await fdeApi(path, body(input.checked)));
      message(describe(input.checked));
      if (state.token) await refreshEvents();
    } catch (error) {
      input.checked = !input.checked;
      message(error.message, true);
    } finally {
      input.disabled = false;
    }
  });
}

function updateScreeningReview(job) {
  const waiting = job.results.some(row => row.needs_review && !row.reviewed);
  byId("screening-review").hidden = "review_duration_sec" in job;
  byId("finish-screening").disabled = waiting;
  byId("screening-review-note").textContent = waiting ? "Record review of the flagged CV first." : "";
}

async function viewJob(job) {
  state.job = job.id;
  const session = state.session;
  byId("apply-filter").disabled = true;
  byId("screening-review").hidden = true;
  setOutcome("screening-next", "Wait for the background job to finish.");
  for (let attempt = 0; attempt < 30; attempt++) {
    if (session !== state.session || job.id !== state.job) return;
    const records = state.lastIntake ? state.lastIntake.body.selected.length : job.results.length + job.duplicates;
    const candidates = records - job.duplicates;
    const merged = job.duplicates === 1 ? "1 duplicate merged" : job.duplicates + " duplicates merged";
    setOutcome("job", "Screening · " + job.status + " · " + records + " records → " + candidates +
      " candidate" + (candidates === 1 ? "" : "s") + " (" + merged + ")");
    if (job.status === "complete") {
      showResults(job.results);
      updateScreeningReview(job);
      byId("filter").hidden = false;
      byId("apply-filter").disabled = false;
      showCost(job);
      setOutcome("screening-next", "Open Page evidence for a CV, or change the experience filter to reuse the saved results.");
      await refreshEvents();
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 250));
    if (session !== state.session) return;
    job = await api("/jobs/" + job.id);
  }
  throw new Error("The background job did not finish within the polling window.");
}

function showCost(job, filterCost) {
  const label = job.ai_cost_mock ? "AI cost (mock price): " : "AI cost (lab-reported): ";
  const reused = job.cache_hits ? " (" + job.cache_hits + " saved result" + (job.cache_hits === 1 ? "" : "s") + " reused)" : "";
  let text = label + (job.cache_hits ? "this read " : "first read ") + usd(job.ai_cost_usd) + reused;
  if (filterCost !== undefined) text += " · re-filter " + usd(filterCost) + " (saved results)";
  setOutcome("ai-cost", text);
}

function resetPacket() {
  state.preparation = null;
  byId("packet").textContent = "Start packet prep";
  byId("packet-view").hidden = true;
  byId("guest-row").hidden = true;
  setOutcome("silico-next", "Select a profile and start packet prep to measure how long the full task takes.");
}

function blindView(target, packet) {
  const list = node("ul");
  for (const excerpt of packet.evidence) list.append(node("li", excerpt));
  target.replaceChildren(node("h2", packet.brand),
    node("p", packet.profile + " · " + packet.focus + " · " + packet.experience_years + " years"), list);
  target.hidden = false;
}

if (guest) {
  byId("staff").hidden = true;
  byId("guest").hidden = false;
  api("/guest?token=" + encodeURIComponent(guest), { authenticate: false })
    .then(packet => blindView(byId("guest-preview"), packet))
    .catch(error => { byId("guest-preview").textContent = error.message; });
} else {
  byId("actor").addEventListener("change", selectRole);
  for (const button of document.querySelectorAll("[data-view]")) {
    button.addEventListener("click", () => openWorkflow(button.dataset.view));
  }
  action(byId("refresh"), refreshEvents);
  action(byId("reset-demo"), async () => {
    await api("/reset", { body: {} });
    byId("years").value = "0";
    await refreshFde();
    await selectRole();
    message("Demo reset: jobs, approvals, packets, guest links, events and FDE switches cleared.");
  });
  const clients = { carbon: "Carbon Bank", silico: "Silico" };
  for (const input of [byId("ai-carbon"), byId("ai-silico")]) {
    const tenant = input.dataset.tenant;
    fdeSwitch(input, "/fde/ai-switch", enabled => ({ tenant, enabled }), enabled => enabled
      ? clients[tenant] + " AI screening is on."
      : clients[tenant] + " AI screening is off. Its new screenings go straight to manual review; the other client is unaffected.");
  }
  fdeSwitch(byId("ai-failure"), "/fde/ai-failure", enabled => ({ enabled }), enabled => enabled
    ? "AI failure simulation is on. New screenings fall back to manual review."
    : "AI failure simulation is off.");
  refreshFde().catch(error => message(error.message, true));
  window.addEventListener("focus", () => {
    if (state.token) refreshEvents().catch(error => message(error.message, true));
  });
  byId("profile").addEventListener("change", resetPacket);
  action(byId("queue"), async () => {
    const selected = Array.from(document.querySelectorAll("#fixtures input:checked"), input => input.value);
    const key = crypto.randomUUID();
    const job = await api("/batches", { body: { selected }, key });
    state.lastIntake = { body: { selected }, key };
    byId("retry").disabled = false;
    await viewJob(job);
  });
  action(byId("retry"), async () => {
    const job = await api("/batches", state.lastIntake);
    message("Same intake key returned the same screening job. Nothing was queued twice.");
    await viewJob(job);
  });
  byId("filter").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.job || byId("apply-filter").disabled) return;
    try {
      const rows = await api("/jobs/" + state.job + "/filter", { body: { minimum_years: Number(byId("years").value) } });
      showResults(rows);
      message("Filtered the saved results. No CV was extracted again.");
      const jobId = state.job;
      const [events, job] = await Promise.all([refreshEvents(), api("/jobs/" + jobId)]);
      const filtered = (events || []).filter(event => event.event_name === "filter_applied").at(-1);
      if (filtered && jobId === state.job) showCost(job, filtered.properties.token_cost_usd);
    } catch (error) { message(error.message, true); }
  });
  action(byId("finish-screening"), async () => {
    const measurement = await api("/jobs/" + state.job + "/complete-review", { body: {} });
    byId("screening-review").hidden = true;
    setOutcome("screening-next", "Screening review confirmed in " + measurement.duration_sec + " s from batch intake.");
    message("Screening stage measurement recorded.");
    await refreshEvents();
  });
  for (const button of document.querySelectorAll("[data-step]")) {
    action(button, () => applyCarbonStep(button.dataset.step));
  }
  action(byId("carbon-continue"), async () => {
    if (!state.carbonNext) return;
    const [step, actor] = state.carbonNext;
    if (state.actor === actor) await applyCarbonStep(step);
    else {
      byId("actor").value = actor;
      await selectRole();
    }
  });
  action(byId("packet"), async () => {
    const profile = byId("profile").value;
    const preparation = state.preparation;
    if (!preparation || preparation.phase === "complete") {
      resetPacket();
      const session = state.session;
      const result = await api("/blind-packet/start", { body: { profile } });
      if (session !== state.session || byId("profile").value !== profile) return;
      state.preparation = { id: result.preparation, phase: "started" };
      byId("packet").textContent = "Create blind shortlist";
      setOutcome("silico-next", "Generate and inspect the shortlist for the selected profile.");
    } else if (preparation.phase === "started") {
      const packet = await api("/blind-packet", { body: { profile, preparation: preparation.id } });
      if (preparation !== state.preparation) return;
      blindView(byId("preview"), packet.preview);
      byId("packet-view").hidden = false;
      byId("guest-link").href = packet.guest_path;
      byId("guest-row").hidden = false;
      preparation.phase = "generated";
      byId("packet").textContent = "Mark packet ready";
      setOutcome("silico-next", "Inspect the preview or guest view, then mark the packet ready to finish timing.");
      await refreshEvents();
    } else if (preparation.phase === "generated") {
      const measurement = await api("/blind-packet/complete", { body: { preparation: preparation.id } });
      if (preparation !== state.preparation) return;
      preparation.phase = "complete";
      byId("packet").textContent = "Prepare this profile again";
      setOutcome("silico-next", "Packet ready in " + measurement.duration_sec + " s from the start of prep.");
      await refreshEvents();
    }
  });
  for (const button of document.querySelectorAll("[data-bench]")) {
    action(button, async () => {
      try {
        const data = await api("/bench/" + button.dataset.bench, { body: { profile: byId("profile").value } });
        setOutcome("bench-state", data.available_in_days ? "Bench ERP roll-off: " + data.available_in_days + " days"
          : data.simulator ? data.simulator + " · " + data.status + (data.reference ? " · " + data.reference : "") : "Tentative reservation in this pod.");
        message("Bench simulator updated.");
      } finally { await refreshEvents(); }
    });
  }
  selectRole();
}
