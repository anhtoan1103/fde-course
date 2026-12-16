"use strict";

const byId = (id) => document.getElementById(id);
const guest = new URLSearchParams(location.search).get("guest");
const state = { token: "", tenant: "", actor: "", carbonNext: null, carbonRow: null, carbonRenderActor: "", carbonRevision: 0, job: null, lastIntake: null,
  preparation: null, session: 0, screenedResults: [], matchFilter: "all", appliedRequirements: null };
const screeningByRole = new Map();
const demoTab = crypto.randomUUID().replaceAll("-", "");
let filterRevision = 0;
const recruiterDecisionLabels = { shortlist: "Recommend for shortlist", hold: "Needs review", decline: "Do not shortlist" };
const requirementFields = ["job-preset", "years", "skills", "preferred-skills"];

const requirementsPresets = {
  data: [5, "SQL, PostgreSQL", "Airflow, Docker"],
  risk: [5, "audit evidence", "access exceptions, reconciliation"],
  qa: [0, "regression", "payments, contract tests"],
};

function screeningStorage(actor) {
  try {
    return JSON.parse(sessionStorage.getItem("talentflow.screening." + actor)) ?? {};
  } catch {
    return {};
  }
}

function rememberScreening(actor, update) {
  try {
    sessionStorage.setItem("talentflow.screening." + actor, JSON.stringify({ ...screeningStorage(actor), ...update }));
  } catch {
    // The live batch remains available in this tab.
  }
}

function lastScreeningActor(actor) {
  try {
    if (actor) sessionStorage.setItem("talentflow.screening.actor", actor);
    return sessionStorage.getItem("talentflow.screening.actor");
  } catch {
    return null;
  }
}

const availableSkills = [
  "access exceptions", "Android", "Airflow", "audit evidence", "contract tests",
  "Docker", "payments", "PostgreSQL", "Python", "reconciliation", "regression",
  "rollout checks", "service retries", "SQL",
];
const skillPickers = document.querySelectorAll("[data-skill-picker]");
const jobChoicesKey = "talentflow.job-choices";
const jobChoices = loadJobChoices();

function loadJobChoices() {
  try {
    const saved = JSON.parse(localStorage.getItem(jobChoicesKey));
    if (Array.isArray(saved?.skills) && Array.isArray(saved?.positions)) {
      return {
        skills: saved.skills,
        positions: saved.positions.map(position => position.confirmed ? position : { name: position.name }),
      };
    }
  } catch {
    // The workbench can still use custom choices for the current page.
  }
  return { skills: [], positions: [] };
}

function saveJobChoices() {
  try {
    localStorage.setItem(jobChoicesKey, JSON.stringify(jobChoices));
  } catch {
    message("Custom choices are available until you reload this page.");
  }
}

const carbonSteps = {
  draft: ["submit", "carbon-recruiter", "Submit requisition", "Submitting routes the requisition to the branch manager."],
  "awaiting branch": ["branch", "carbon-branch", "Approve requisition", "Review the hiring request before approving the backfill. Offer recording stays locked until branch approval."],
  "branch approved": ["offer", "carbon-recruiter", "Record issued offer", "Recording the offer routes the requisition to Risk for clearance."],
  "offer issued": ["risk", "carbon-risk", "Clear risk review", "Review the candidate and the recorded offer before clearing onboarding."],
  "risk cleared": ["onboard", "carbon-recruiter", "Mark ready for payroll", "Confirm onboarding to make the payroll handoff available."],
  "ready for payroll": ["handoff", "carbon-payroll", "Request payroll handoff", "VN-PaySync holds the request if the mock cutoff lock is active."],
};
const releasePayroll = ["unlock", "carbon-payroll", "Lift mock payroll lock", "The handoff is queued. When the lock is released, VN-PaySync acknowledges it automatically under the same reference."];
const returnForReview = ["resubmit", "carbon-recruiter", "Resubmit for review", "Review the rejection reason before resubmitting to the same approver."];
const rejectionActions = { branch: "Reject requisition", risk: "Reject risk clearance" };
const approvalTimeline = [
  ["Submit requisition", "Recruiter"], ["Approve before offer", "Branch manager and Recruiter"],
  ["Review after offer", "Risk reviewer and Recruiter"], ["Hold the handoff", "VN-PaySync lock check"],
  ["Release and confirm", "Payroll operator"],
];
const approvalMilestones = { draft: 0, "awaiting branch": 1, "branch approved": 1,
  "offer issued": 2, "risk cleared": 2, "ready for payroll": 3 };
const approvalLabels = {
  submit: "Requisition submitted", branch: "Branch approval recorded", offer: "Offer issued",
  risk: "Risk cleared", onboard: "Onboarding ready", handoff: "Payroll handoff",
  unlock: "Payroll lock lifted", escalate: "Early exception flagged",
  "reject-branch": "Requisition rejected", "reject-risk": "Risk clearance rejected", resubmit: "Resubmitted for review",
};

function node(name, text, className) {
  const element = document.createElement(name);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function readSkills(id) {
  return byId(id).value.split(",").map(skill => skill.trim()).filter(Boolean);
}

function askJobChoice(title, label, maxLength, save, initial = "") {
  const dialog = byId("job-choice-dialog");
  const form = byId("job-choice-form");
  const input = byId("job-choice-name");
  byId("job-choice-title").textContent = title;
  byId("job-choice-label").textContent = label;
  input.maxLength = maxLength;
  input.value = initial;
  input.setCustomValidity("");
  form.onsubmit = event => {
    event.preventDefault();
    const name = input.value.trim().replace(/\s+/g, " ");
    const error = name ? save(name) : "Enter a name.";
    if (error) {
      input.setCustomValidity(error);
      input.reportValidity();
      return;
    }
    dialog.close();
  };
  dialog.showModal();
  input.focus();
  input.select();
}

function addPositionOption({ name }) {
  const option = node("option", name);
  option.value = positionId(name);
  byId("job-preset").add(option);
  return option;
}

function positionId(name) {
  return "position:" + name.toLowerCase();
}

function selectedCustomPosition() {
  const id = byId("job-preset").value;
  return jobChoices.positions.find(position => positionId(position.name) === id);
}

function updatePositionNote() {
  const isCustom = Boolean(selectedCustomPosition());
  const note = byId("position-requirements-note");
  note.hidden = !isCustom;
  if (isCustom) note.textContent = readSkills("skills").length
    ? "Screening checks the required skills and minimum experience you set for this position."
    : "Set at least one required skill before comparing CVs for this position.";
}

function savePositionRequirements(requirements) {
  if (!requirements.custom_position) return;
  const position = jobChoices.positions.find(choice => positionId(choice.name) === requirements.position);
  if (!position) return;
  const { minimum_years, required_skills, preferred_skills } = requirements;
  position.criteria = [minimum_years, required_skills.join(", "), preferred_skills.join(", ")];
  position.confirmed = true;
  saveJobChoices();
}

function renderSkillPicker(picker) {
  const id = picker.dataset.skillPicker;
  const search = picker.querySelector("input[type=search]");
  const options = picker.querySelector(".skill-options");
  const summary = picker.querySelector(".skill-selection");
  const status = picker.querySelector(".skill-message");
  const add = picker.querySelector("button");
  const selected = readSkills(id);
  const skills = new Map([...availableSkills, ...jobChoices.skills, ...selected]
    .map(skill => [skill.toLowerCase(), skill]));
  const query = search.value.trim().toLowerCase();

  function saveSelection() {
    byId(id).value = selected.join(", ");
    summary.textContent = selected.join(", ") || "None selected";
    add.disabled = selected.length >= 8;
    status.textContent = selected.length >= 8 ? "Up to 8 skills per box." : "";
  }

  options.replaceChildren();
  for (const [key, skill] of skills) {
    if (!key.includes(query)) continue;
    const label = node("label");
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.checked = selected.includes(skill);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked && selected.length >= 8) {
        checkbox.checked = false;
        return;
      }
      if (checkbox.checked) selected.push(skill);
      else selected.splice(selected.indexOf(skill), 1);
      saveSelection();
      updatePositionNote();
      if (state.screenedResults.length) renderResults();
    });
    label.append(checkbox, node("span", skill));
    options.append(label);
  }
  if (!options.childElementCount) options.append(node("p", "No matching skills."));
  add.onclick = () => {
    const title = id === "skills" ? "Add required skill" : "Add preferred skill";
    askJobChoice(title, "Skill name", 48, name => {
      if (name.includes(",")) return "Enter one skill at a time, without commas.";
      const skill = skills.get(name.toLowerCase()) ?? name;
      if (selected.includes(skill)) return "This skill is already selected.";
      if (!skills.has(name.toLowerCase())) {
        jobChoices.skills.push(skill);
        saveJobChoices();
      }
      selected.push(skill);
      saveSelection();
      for (const box of skillPickers) {
        if (box === picker) search.value = "";
        renderSkillPicker(box);
      }
      updatePositionNote();
      if (state.screenedResults.length) renderResults();
    }, search.value.trim());
  };
  saveSelection();
}

function resetSkillPickers() {
  for (const picker of skillPickers) {
    picker.querySelector("input[type=search]").value = "";
    renderSkillPicker(picker);
  }
  byId("screening-position").textContent = byId("job-preset").selectedOptions[0]?.textContent ?? "";
  updatePositionNote();
}

async function api(path, { body, key, reviewKey, authenticate = true } = {}) {
  const headers = {};
  if (reviewKey) headers["X-OpenRouter-Key"] = reviewKey;
  if (authenticate && state.token) headers.Authorization = "Bearer " + state.token;
  if (key) headers["Idempotency-Key"] = key;
  const multipart = body instanceof FormData;
  if (body !== undefined && !multipart) headers["Content-Type"] = "application/json";
  const response = await fetch("/api" + path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined || multipart ? body : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "The request failed.");
    error.status = response.status;
    throw error;
  }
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
  if (view === "returns") {
    if (state.actor === "carbon-recruiter") {
      showView(view);
      await refreshCarbon();
    }
    return;
  }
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

function renderFacts(id, entries) {
  byId(id).replaceChildren(...entries.flatMap(([label, value]) => [node("dt", label), node("dd", value)]));
}

function renderCarbonCandidate(candidate, offerRecorded = false) {
  byId("carbon-candidate").hidden = !candidate;
  byId("carbon-candidate-name").textContent = candidate?.name ?? "";
  byId("carbon-candidate-summary").textContent = candidate ? candidate.focus + " · " + candidate.years + " years" : "";
  byId("carbon-offer-status").textContent = candidate
    ? offerRecorded ? "Offer recorded by Recruiting" : "Offer pending"
    : "";
  const pages = candidate?.pages ?? [];
  byId("carbon-cv-label").textContent = "Read CV evidence (" + pages.length + " pages)";
  byId("carbon-cv").hidden = !pages.length;
  byId("carbon-cv-pages").replaceChildren(...pages.map(page => {
    const item = node("li");
    item.append(node("strong", "Page " + page.page), document.createTextNode(page.excerpt));
    return item;
  }));
}

async function refreshEvents() {
  const session = state.session;
  const events = await api("/events");
  if (session !== state.session) return;
  const latest = events.at(-1);
  byId("latest-event").textContent = latest ? JSON.stringify(latest) : "Run a demo step to see its JSON here.";
  byId("events").textContent = JSON.stringify(events.slice().reverse(), null, 2);
}

async function refreshCarbon() {
  if (state.tenant !== "carbon") {
    setOutcome("carbon-state", "Select a Carbon Bank demo role to work on this requisition.");
    byId("carbon-actions").hidden = true;
    byId("carbon-continue").hidden = true;
    byId("carbon-reject").hidden = true;
    state.carbonNext = null;
    return;
  }
  const session = state.session;
  const revision = ++state.carbonRevision;
  byId("carbon-actions").hidden = false;
  const row = await api("/carbon");
  if (session === state.session && revision === state.carbonRevision) carbonState(row);
}

function renderReturns(row) {
  const { brief, history, rejection } = row;
  const position = brief.reference + " · " + brief.position;
  byId("returns-nav").textContent = rejection ? "Returned requests (1)" : "Returned requests";
  byId("returns-summary").textContent = rejection ? "1 request needs your attention." : "No requests need your attention.";
  byId("return-request").hidden = !rejection;
  if (rejection) {
    byId("return-position").textContent = position;
    renderFacts("return-details", [["Returned by", rejection.role], ["Reason", rejection.reason]]);
    byId("return-resubmit").textContent = "Resubmit to " + rejection.role;
  }
  const previous = history.filter(event => event.action === "reject-branch" || event.action === "reject-risk");
  if (rejection) previous.pop();
  byId("returns-history").hidden = !previous.length;
  byId("returns-list").replaceChildren(...previous.reverse().map(event => {
    const item = node("li");
    item.append(node("strong", position), node("small", "Resubmitted to " + event.role), node("p", event.reason));
    return item;
  }));
}

function carbonState(row) {
  if (state.carbonRenderActor === state.actor && JSON.stringify(state.carbonRow) === JSON.stringify(row)) return;
  state.carbonRow = row;
  state.carbonRenderActor = state.actor;
  const { brief, candidate, history, rejection } = row;
  if (state.actor === "carbon-recruiter") renderReturns(row);
  byId("carbon-case").textContent = brief.reference + " · " + brief.position + " · Carbon Bank";
  renderFacts("carbon-brief", [
    ["Position", brief.position], ["Team", brief.team], ["Headcount", brief.opening], ["Hiring reason", brief.reason],
  ]);
  renderCarbonCandidate(candidate, history.some(event => event.action === "offer"));
  const escalation = row.escalated ? " · Early exception flagged" : "";
  setOutcome("carbon-state", rejection ? "Requisition: rejected" : "Requisition: " + row.stage + escalation);
  byId("carbon-current").dataset.rejected = Boolean(rejection);
  byId("carbon-rejection").hidden = !rejection;
  if (rejection) {
    byId("carbon-rejection").textContent = "Rejected by " + rejection.role + (rejection.reason ? " · " + rejection.reason : "");
  }
  byId("carbon-current").dataset.payroll = row.payroll;
  byId("payroll-card").dataset.payroll = row.payroll;
  const finished = row.payroll === "acknowledged";
  const active = row.payroll === "held" ? 4 : approvalMilestones[row.stage];
  byId("approval-timeline").replaceChildren(...approvalTimeline.map(([label, owner], index) => {
    const step = node("li");
    const status = finished ? "Done" : index === 3 && row.payroll === "held" ? "Held"
      : index < active ? "Done" : index > active ? "Pending" : rejection ? "Rejected" : "Current";
    step.dataset.state = status.toLowerCase();
    if (index === active && !finished) step.setAttribute("aria-current", "step");
    step.append(node("span", status), node("strong", label), node("small", owner));
    return step;
  }));
  renderFacts("payroll-receipt", [
    ["Handoff status", row.payroll === "held" ? "Held in queue" : row.payroll], ["Mock lock", row.payroll_locked ? "Active" : "Released"],
    ["Handoff reference", row.payroll_reference ?? "Pending"], ["Acknowledged handoffs", finished ? "1" : "0"],
  ]);
  byId("approval-history").replaceChildren(...(row.history.length ? row.history.map(event => {
    const label = event.action === "handoff" || event.action === "unlock"
      ? approvalLabels[event.action] + " · " + event.payroll : approvalLabels[event.action];
    return node("li", label + " · " + event.role + (event.elapsed_sec === null ? "" : " · +" + event.elapsed_sec + " s")
      + (event.reason ? " · " + event.reason : ""));
  }) : [node("li", "The requisition is still a draft.")]));
  const next = rejection ? returnForReview
    : row.payroll === "acknowledged" ? null : row.payroll === "held" ? releasePayroll : carbonSteps[row.stage];
  const branch = row.history.find(event => event.action === "branch");
  byId("branch-timing").textContent = branch
    ? "Submission to branch approval: " + branch.elapsed_sec + " s in this demo."
    : "Branch approval timer starts on submission.";
  state.carbonNext = next;
  const button = byId("carbon-continue");
  const reject = byId("carbon-reject");
  const [step, approver] = next ?? [];
  reject.hidden = state.actor !== approver || !rejectionActions[step];
  reject.textContent = rejectionActions[step] ?? "";
  const assignee = byId("carbon-open-assignee");
  const gate = byId("carbon-check-gate");
  const checkOffer = row.stage === "awaiting branch";
  gate.hidden = Boolean(rejection) || state.actor !== "carbon-recruiter" || (!checkOffer && row.stage !== "offer issued");
  byId("carbon-check-role").hidden = Boolean(rejection) || state.actor !== "carbon-recruiter" || !checkOffer;
  byId("carbon-escalate").hidden = Boolean(rejection) || row.escalated || state.actor !== "carbon-recruiter" ||
    (!checkOffer && row.stage !== "branch approved");
  gate.textContent = checkOffer ? "Test offer before approval" : "Test onboarding before Risk clearance";
  byId("carbon-retry-handoff").hidden = state.actor !== "carbon-payroll" || !row.payroll_reference;
  button.hidden = !next;
  assignee.hidden = true;
  if (!next) {
    setOutcome("carbon-owner", "Payroll acknowledged the handoff");
    setOutcome("carbon-next", "The receipt and approval history record the completed requisition.");
    return;
  }
  const [, actor, label, instruction] = next;
  const roleName = byId("actor").querySelector(`option[value="${actor}"]`).text.split(" · ")[1];
  const assigned = state.actor === actor;
  setOutcome("carbon-owner", (assigned ? "Your action · " : "Waiting for ") + roleName);
  setOutcome("carbon-next", instruction);
  button.textContent = assigned ? label : "Switch to " + roleName;
  if (!assigned) {
    assignee.href = "/?view=" + (rejection ? "returns" : "carbon") + "&actor=" + actor;
    assignee.textContent = "Open " + roleName + " view";
    assignee.hidden = false;
  }
}

async function applyCarbonStep(step, body = {}) {
  const session = state.session;
  const row = await api("/carbon/" + step, { body });
  if (session !== state.session) return;
  state.carbonRevision++;
  carbonState(row);
  message("Carbon workflow updated.");
  await refreshEvents();
  return row;
}

function showCvCounts({ samples, new_uploads }) {
  byId("select-all-cvs").disabled = samples + new_uploads === 0;
  byId("select-all-cvs").textContent = "Run all workspace CVs (" + (samples + new_uploads) + ")";
  byId("workspace-cv-count").textContent = (samples + new_uploads) + " unique CVs in this workspace · "
    + samples + " samples + " + new_uploads + " new uploads since the demo started";
}

async function selectRole() {
  const selector = byId("actor");
  const previousProfile = byId("profile").value;
  selector.disabled = true;
  const navButtons = document.querySelectorAll("[data-view]");
  for (const button of navButtons) button.disabled = true;
  byId("queue").disabled = true;
  byId("select-all-cvs").disabled = true;
  byId("upload-cvs").disabled = true;
  byId("cv-files").disabled = true;
  const actorId = selector.value;
  byId("returns-nav").hidden = actorId !== "carbon-recruiter";
  if (actorId !== "carbon-recruiter" && !byId("returns").hidden) showView("screening");
  if (actorId !== state.actor) {
    state.carbonRow = null;
    state.carbonRenderActor = "";
    byId("carbon-cv").open = false;
    renderCarbonCandidate(null);
  }
  if (state.actor) {
    screeningByRole.set(state.actor, {
      fields: requirementFields.map(id => byId(id).value),
      aiDescription: byId("ai-job-description").value,
      job: state.job, lastIntake: state.lastIntake, results: state.screenedResults,
      matchFilter: state.matchFilter, order: byId("result-order").value,
      appliedRequirements: state.appliedRequirements,
    });
  }
  const saved = { ...screeningStorage(actorId), ...screeningByRole.get(actorId) };
  const session = ++state.session;
  try {
    const actor = await api("/session", { body: { actor: actorId, tab: demoTab }, authenticate: false });
    state.reviewKeyRequired = actor.review_key_required;
    byId("ai-control-scope").textContent = actor.tab_controls
      ? "Simulation for this tab and client. Run a new sample batch after changing a switch."
      : "Applies to new sample screenings for this client.";
    state.token = actor.token;
    showCvCounts(actor.cv_counts);
    state.tenant = actor.tenant;
    byId("tenant-controls").hidden = !actor.can_set_controls;
    byId("tenant-control-label").textContent = (actor.tenant === "carbon" ? "Carbon Bank" : "Silico") + " AI controls";
    byId("ai-enabled").checked = actor.ai_controls.enabled;
    byId("ai-failure").checked = actor.ai_controls.failure;
    state.actor = actorId;
    lastScreeningActor(actorId);
    byId("ai-review-settings").hidden = !actor.ai_review;
    byId("ai-job-description").value = saved?.aiDescription ?? "";
    state.lastIntake = null;
    state.job = null;
    state.appliedRequirements = null;
    byId("retry").disabled = true;
    byId("apply-filter").disabled = true;
    byId("match-summary").hidden = true;
    byId("screening-results-title").hidden = true;
    byId("screening-tab-row").hidden = true;
    byId("result-controls").hidden = true;
    state.matchFilter = saved?.matchFilter ?? "all";
    byId("result-order").value = saved?.order ?? "match";
    const fields = saved?.fields ?? ["data", ...requirementsPresets.data];
    requirementFields.forEach((id, index) => { byId(id).value = fields[index]; });
    resetSkillPickers();
    state.screenedResults = [];
    byId("screening-review").hidden = true;
    setOutcome("screening-next", "Add PDFs to start screening.");
    resetPacket();
    setBenchAction("roll-offs");
    for (const id of ["bench-state", "job"]) byId(id).hidden = true;
    byId("results").replaceChildren();
    const fixtures = await api("/fixtures");
    if (session !== state.session) return;
    const checkboxes = fixtures.map((row, index) => {
      const label = node("label");
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.name = "fixture";
      checkbox.value = row.id;
      checkbox.checked = index < 3 || ["cb-data-engineer", "cb-data-associate"].includes(row.id);
      label.append(checkbox, document.createTextNode(row.focus + " · " + row.source + " · " + row.pages + " pages"));
      return label;
    });
    byId("fixtures").replaceChildren(...checkboxes);
    byId("queue").disabled = fixtures.length === 0;
    byId("cv-files").value = "";
    byId("cv-upload-selection").hidden = true;
    byId("cv-files").disabled = false;
    const profiles = new Map(fixtures.map((row) => [row.id, row.focus]));
    byId("profile").replaceChildren(...Array.from(profiles, ([id, title]) => new Option(title, id)));
    if (profiles.has(previousProfile)) byId("profile").value = previousProfile;
    byId("silico-context").textContent = actor.tenant === "silico" ? "Silico · " + actor.pod.toUpperCase() + " pod" : "";
    const active = document.querySelector('[data-view][aria-current="page"]');
    if (active.dataset.view !== "screening" && active.dataset.view !== state.tenant &&
        !(active.dataset.view === "returns" && actorId === "carbon-recruiter")) showView("screening");
    if (saved?.pending) {
      try {
        const pendingJob = await api("/batches/lookup?key=" + encodeURIComponent(saved.pending.key));
        saved.job = pendingJob.id;
        rememberScreening(actorId, { job: pendingJob.id, pending: null });
      } catch (error) {
        if (error.status !== 404) throw error;
        setOutcome("screening-next", "The last upload did not reach the queue. Select the same files to retry.");
      }
    }
    if (saved?.job) await restoreScreening(saved);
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
  state.screenedResults = results;
  byId("screening-results-title").hidden = false;
  byId("screening-tab").href = "/?actor=" + encodeURIComponent(state.actor) + "&job=" + encodeURIComponent(state.job);
  byId("screening-tab-row").hidden = false;
  renderResults();
}

function renderResults() {
  const results = state.screenedResults;
  const selector = byId("job-preset");
  const applied = state.appliedRequirements;
  const customChanged = selectedCustomPosition() && applied && (
    String(applied.minimum_years) !== byId("years").value ||
    applied.required_skills.join(", ") !== byId("skills").value ||
    applied.preferred_skills.join(", ") !== byId("preferred-skills").value
  );
  if (applied?.position !== selector.value || customChanged) {
    byId("result-controls").hidden = true;
    byId("match-summary").hidden = true;
    byId("results").replaceChildren(node("p", "Apply the current requirements to compare this position with the saved CVs."));
    return;
  }
  byId("result-controls").hidden = false;
  const counts = { meets: 0, review: 0, missing: 0 };
  for (const row of results) counts[row.job_match.status]++;
  const statusNames = {all: "All", meets: "Meets requirements", review: "Needs review", missing: "Requirements not met"};
  for (const button of byId("result-status").querySelectorAll("[data-match]")) {
    const key = button.dataset.match;
    button.textContent = statusNames[key] + " (" + (key === "all" ? results.length : counts[key]) + ")";
    button.setAttribute("aria-pressed", String(key === state.matchFilter));
  }
  const visible = results.filter(row => state.matchFilter === "all" || row.job_match.status === state.matchFilter);
  if (byId("result-order").value === "years") visible.sort((a, b) => (b.years ?? -1) - (a.years ?? -1));
  const title = selector.selectedOptions[0].textContent;
  setOutcome("match-summary", title + " · Showing " + visible.length + " of " + results.length + " candidates");
  if (!visible.length) {
    byId("results").replaceChildren(node("p", "No candidates in this view. Choose another status."));
    return;
  }
  byId("results").replaceChildren(...visible.map((row) => {
    const card = node("article", undefined, "result");
    const heading = row.focus + " · " + (row.years === null ? "Experience unverified" : row.years + " years");
    let status = row.uploaded ? "All PDF pages read" : "All fixture pages read";
    if (row.reviewed) status = "Recruiter review recorded";
    else if (!row.evidence.length) status = "No readable text · request a text PDF or review manually";
    else if (row.missing_pages?.length) status = "Unreadable page · needs manual review";
    else if (row.needs_review) status = "Manual review required";
    if (row.extraction_note && !row.reviewed) status = row.extraction_note;
    card.append(node("strong", heading), node("p", status));
    if (row.version) card.append(node("p", "Current CV version " + row.version));
    if (row.recruiter_decision) {
      card.append(node("p", "Recruiter decision · " + recruiterDecisionLabels[row.recruiter_decision.decision]));
    }
    if (row.already_on_file) card.append(node("p", "Duplicate CV · already on file", "duplicate-cv"));
    const match = row.job_match;
    card.append(node("p", statusNames[match.status], "match-label " + match.status));
    if (match.minimum_years > 0) {
      const yearsCheck = row.years === null ? "Unverified" : row.years >= match.minimum_years ? "Met" : "Below minimum";
      card.append(node("p", "Minimum " + match.minimum_years + " years · " + yearsCheck));
    }
    const evidence = node("details");
    evidence.append(node("summary", "Page evidence (" + row.evidence.length + ")"));
    const evidenceList = node("ul");
    const pageItems = new Map();
    for (const page of row.evidence) {
      const item = node("li", "Page " + page.page + " · " + page.excerpt);
      pageItems.set(page.page, item);
      evidenceList.append(item);
    }
    evidence.append(evidenceList);
    const openCitation = page => {
      const citation = node("button", "Page " + page, "citation");
      citation.type = "button";
      citation.addEventListener("click", () => {
        evidence.open = true;
        for (const item of pageItems.values()) item.classList.toggle("cited-page", item === pageItems.get(page));
        pageItems.get(page)?.scrollIntoView({ block: "nearest" });
      });
      return citation;
    };
    if (row.ai_eligible && !byId("ai-review-settings").hidden && match.skills.length + match.preferred.length) {
      card.append(aiReviewPanel(row, title, openCitation));
    }
    for (const [label, skills] of [["Required", match.skills], ["Preferred", match.preferred]]) {
      if (!skills.length) continue;
      const found = skills.filter(skill => skill.pages.length).length;
      card.append(node("h4", label + " skills · " + found + " of " + skills.length + " evidenced"));
      const checks = node("ul", undefined, "skill-checks");
      for (const skill of skills) {
        const item = node("li", skill.skill + (skill.pages.length ? " · " : " · No evidence in readable pages"));
        for (const page of skill.pages) {
          item.append(openCitation(page));
        }
        checks.append(item);
      }
      card.append(checks);
    }
    if (row.missing_pages?.length) card.append(node("p", "Unreadable pages: " + row.missing_pages.join(", ")));
    if (row.screening_source && !(row.reviewed && row.needs_review)) {
      const score = Number.isFinite(row.match_score) ? " · score " + row.match_score : "";
      const decision = row.needs_review ? "" : " · " + row.decision;
      card.append(node("p", row.screening_source + score + decision));
    }
    if (row.private_note) card.append(node("p", "Private pod note: " + row.private_note));
    card.append(evidence);
    if (row.uploaded && state.tenant === "silico") {
      const jobId = state.job;
      const create = node("button", row.upload_packet_id ? "Replace blind profile link" : "Create blind profile");
      create.type = "button";
      const review = node("div", undefined, "workbench-grid");
      const source = node("section");
      source.append(evidence);
      const guestPreview = node("section", undefined, "result");
      guestPreview.hidden = true;
      const controls = node("div", undefined, "actions");
      controls.append(create);
      review.append(source, guestPreview);
      card.append(review, controls);
      const revoke = node("button", "Revoke guest link", "secondary");
      revoke.type = "button";
      revoke.hidden = !row.upload_packet_id;
      const open = node("a", "Open guest link");
      open.target = "_blank";
      open.rel = "noopener noreferrer";
      open.hidden = true;
      controls.append(open, revoke);
      action(create, async () => {
        const packet = await api("/jobs/" + jobId + "/blind-profile", { body: {profile: row.id} });
        row.upload_packet_id = packet.packet_id;
        evidence.open = true;
        blindView(guestPreview, packet.preview);
        open.href = packet.guest_path;
        open.hidden = revoke.hidden = false;
        create.textContent = "Replace blind profile link";
      });
      action(revoke, async () => {
        await api("/blind-packet/" + row.upload_packet_id + "/revoke", { body: {} });
        delete row.upload_packet_id;
        open.hidden = revoke.hidden = guestPreview.hidden = true;
        create.textContent = "Create blind profile";
      });
      card.append(node("p", "Bench availability unverified for uploaded CVs."));
    }
    if (!row.uploaded) {
      const panel = node("details", undefined, "workflow-details");
      panel.append(node("summary", "Preview masked AI input"));
      const job = state.job;
      const full = node("button", "Open sample PDF", "secondary");
      full.type = "button";
      action(full, async () => {
        const tab = window.open("about:blank", "_blank");
        if (!tab) throw new Error("Allow pop-ups to view the sample PDF.");
        tab.opener = null;
        try {
          const response = await fetch("/api/jobs/" + job + "/pdf/" + encodeURIComponent(row.id),
            { headers: { Authorization: "Bearer " + state.token } });
          if (!response.ok) throw new Error("Sample PDF unavailable.");
          const url = URL.createObjectURL(await response.blob());
          tab.location.replace(url);
          setTimeout(() => URL.revokeObjectURL(url), 60000);
          await refreshEvents();
        } catch (error) { tab.close(); throw error; }
      });
      card.append(full);
      panel.addEventListener("toggle", async () => {
        if (!panel.open || panel.dataset.loaded) return;
        panel.dataset.loaded = "true";
        try {
          const view = await api("/jobs/" + job + "/ai-input/" + encodeURIComponent(row.id));
          const list = node("ul");
          for (const page of view.pages) list.append(node("li", "Page " + page.page + " · " + page.excerpt));
          panel.append(list);
          await refreshEvents();
        } catch (error) { delete panel.dataset.loaded; message(error.message, true); }
      });
      card.append(panel);
    }
    if (!row.reviewed) {
      const review = node("button", "Record recruiter review", "secondary");
      review.type = "button";
      action(review, async () => {
        const session = state.session;
        const job = await api("/jobs/" + state.job + "/review", { body: { profile: row.id } });
        if (session !== state.session || job.id !== state.job) return;
        showResults(state.screenedResults.map(result => result.id === row.id ? {...result, reviewed: true} : result));
        updateScreeningReview(job);
        message("Recruiter review recorded.");
        await refreshEvents();
      });
      card.append(review);
    }
    card.append(screeningDecision(row), screeningReplacement(row));
    return card;
  }));
}

function screeningDecision(row) {
  const details = node("details", undefined, "workflow-details");
  details.append(node("summary", "Record recruiter decision"));
  if (row.recruiter_decision) {
    const { decision, reason } = row.recruiter_decision;
    details.append(node("p", recruiterDecisionLabels[decision] + " · " + reason));
  }
  const form = node("form", undefined, "screening-card-form");
  const select = node("select");
  select.setAttribute("aria-label", "Recruiter decision");
  for (const [choice, label] of Object.entries(recruiterDecisionLabels)) select.add(new Option(label, choice));
  select.value = row.recruiter_decision?.decision ?? "hold";
  const input = node("input");
  input.type = "text";
  input.required = true;
  input.maxLength = 240;
  input.placeholder = "Reason for decision";
  input.setAttribute("aria-label", "Reason for decision");
  const button = node("button", "Save decision", "secondary");
  form.append(select, input, button);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const session = state.session;
    button.disabled = true;
    try {
      const job = await api("/jobs/" + state.job + "/review", { body: {
        profile: row.id, decision: select.value, reason: input.value,
      } });
      if (session !== state.session || job.id !== state.job) return;
      const recorded = job.results.find(result => result.id === row.id);
      showResults(state.screenedResults.map(result => result.id === row.id ? { ...result, ...recorded } : result));
      updateScreeningReview(job);
      message("Recruiter decision saved with its reason.");
      await refreshEvents();
    } catch (error) {
      if (session === state.session) message(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
  details.append(form);
  return details;
}

function screeningReplacement(row) {
  const details = node("details", undefined, "workflow-details");
  const form = node("form", undefined, "screening-card-form");
  const input = node("input");
  input.type = "file";
  input.accept = ".pdf,application/pdf";
  input.required = true;
  input.setAttribute("aria-label", "Replacement CV PDF");
  const button = node("button", "Read replacement PDF", "secondary");
  const status = node("p");
  status.setAttribute("role", "status");
  form.append(input, button, status);
  details.append(node("summary", row.missing_pages?.length ? "Replace unreadable CV" : "Upload revised CV"), form);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const session = state.session;
    const jobId = state.job;
    const isCurrent = () => session === state.session && jobId === state.job;
    const body = new FormData();
    body.append("files", input.files[0]);
    button.disabled = true;
    status.textContent = "Reading this CV. Other results are still available.";
    try {
      let job = await api("/jobs/" + jobId + "/replace/" + encodeURIComponent(row.id), { body });
      for (let attempt = 0; job.replacement && attempt < 120 && isCurrent(); attempt++) {
        await new Promise(resolve => setTimeout(resolve, 500));
        if (isCurrent()) job = await api("/jobs/" + jobId);
      }
      if (!isCurrent()) return;
      if (job.replacement) throw new Error("The replacement is still processing. Reopen this batch to check progress.");
      showJobStatus(job);
      if (await applyRequirements(jobId, readRequirements())) updateScreeningReview(job);
      message((job.results.some(result => result.id === row.id) ? "CV retried" : "CV version updated")
        + " in the same batch. Other CVs kept their results.");
      await refreshEvents();
    } catch (error) {
      if (isCurrent()) {
        status.textContent = error.message;
        message(error.message, true);
      }
    } finally {
      button.disabled = false;
    }
  });
  return details;
}

function aiReviewPanel(row, title, openCitation) {
  const profile = row.id;
  const job = state.job;
  const panel = node("section", undefined, "ai-cv-review");
  const button = node("button", "Find evidence with AI", "secondary");
  button.type = "button";
  const summary = node("p");
  summary.setAttribute("role", "status");
  const keyInput = node("input");
  if (state.reviewKeyRequired) {
    keyInput.type = "password";
    keyInput.autocomplete = "off";
    keyInput.placeholder = "OpenRouter API key";
    keyInput.setAttribute("aria-label", "OpenRouter API key");
    panel.append(node("p", "Your key is used for one OpenRouter request. Provider charges may apply."), keyInput);
  }
  const preview = node("div");
  if (row.uploaded) {
    panel.append(node("p", "Preview the CV text before sending it to OpenRouter."), preview);
  }
  panel.append(button, summary);
  action(button, async () => {
    if (row.uploaded && !preview.childElementCount) {
      const view = await api("/jobs/" + job + "/ai-input/" + encodeURIComponent(profile));
      for (const page of view.pages) {
        preview.append(node("strong", "Page " + page.page), node("p", page.excerpt));
      }
      preview.append(node("p", "Check for remaining personal details. Continue only if you can share this text and the job criteria with OpenRouter."));
      button.textContent = "Send to OpenRouter";
      return;
    }
    const { minimum_years, required_skills, preferred_skills } = readRequirements();
    const applied = state.appliedRequirements;
    if (!applied || minimum_years !== applied.minimum_years ||
        required_skills.join(", ") !== applied.required_skills.join(", ") ||
        preferred_skills.join(", ") !== applied.preferred_skills.join(", ")) {
      summary.textContent = "Apply the current requirements before running AI review.";
      return;
    }
    const reviewKey = keyInput.value.trim();
    if (state.reviewKeyRequired && !reviewKey) {
      summary.textContent = "Enter your OpenRouter API key to run this review.";
      keyInput.focus();
      return;
    }
    keyInput.value = "";
    panel.querySelector("ul")?.remove();
    summary.textContent = "Checking CV evidence with OpenRouter…";
    try {
      const result = await api("/jobs/" + job + "/ai-review", { reviewKey, body: {
        profile, confirmed_upload: Boolean(row.uploaded), position: title, description: byId("ai-job-description").value,
        required_skills, preferred_skills,
      } });
      const items = node("ul");
      for (const { skill, required, evidence } of result.criteria) {
        const item = node("li");
        item.append(node("strong", (required ? "Required: " : "Preferred: ") + skill + " · "));
        if (evidence) item.append(openCitation(evidence.page), document.createTextNode("“" + evidence.quote + "”"));
        else item.append(document.createTextNode("Needs review · no verified citation"));
        items.append(item);
      }
      summary.textContent = "AI evidence · " + result.model + " · Recruiter confirmation";
      panel.append(items);
      await refreshEvents();
    } catch (error) {
      summary.textContent = error.message;
    }
  });
  return panel;
}

function readRequirements() {
  const minimum_years = Number(byId("years").value);
  const required_skills = readSkills("skills");
  const preferred_skills = readSkills("preferred-skills");
  if (!Number.isInteger(minimum_years) || minimum_years < 0 || minimum_years > 40 || byId("years").value === "") {
    throw new Error("Enter a whole number of years from 0 to 40.");
  }
  if ([required_skills, preferred_skills].some(list => list.length > 8 || list.some(skill => skill.length > 48))) {
    throw new Error("Enter up to eight skills per list, each no more than 48 characters.");
  }
  const custom_position = Boolean(selectedCustomPosition());
  if (custom_position && !required_skills.length) {
    throw new Error("Choose at least one required skill for this position.");
  }
  return { position: byId("job-preset").value, minimum_years, required_skills, preferred_skills, custom_position };
}

async function applyRequirements(jobId, requirements) {
  const session = state.session;
  const revision = ++filterRevision;
  const { position, ...criteria } = requirements;
  const rows = await api("/jobs/" + jobId + "/filter", { body: criteria });
  if (session !== state.session || jobId !== state.job || revision !== filterRevision) return false;
  state.appliedRequirements = requirements;
  showResults(rows);
  rememberScreening(state.actor, { job: jobId, appliedRequirements: requirements,
    fields: requirementFields.map(id => byId(id).value) });
  return true;
}

function updateScreeningReview(job) {
  showJobStatus(job);
  const waiting = job.results.some(row => row.needs_review && !row.reviewed);
  byId("screening-review").hidden = "review_duration_sec" in job;
  byId("finish-screening").disabled = waiting;
  byId("screening-review-note").textContent = waiting ? "Record review of the flagged CV first." : "";
}

function showJobStatus(job) {
  const ready = job.results.filter(result => !result.needs_review || result.reviewed).length;
  const status = ["Job " + job.id.slice(0, 8), job.status === "complete" ? "Complete" : "Reading CVs",
    job.results.length + "/" + job.total + " processed",
    ready + " ready", (job.results.length - ready) + " needing review", "duplicates merged: " + job.duplicates];
  if (job.already_on_file) status.push("duplicate CVs already on file: " + job.already_on_file);
  if (job.reused) status.push("saved CV results reused: " + job.reused);
  setOutcome("job", status.join(" · "));
}

async function restoreScreening(saved) {
  let job;
  try {
    job = await api("/jobs/" + saved.job);
  } catch (error) {
    if (error.status !== 404) throw error;
    setOutcome("screening-next", "This role's previous batch is no longer available. Queue a new batch.");
    return;
  }
  state.job = job.id;
  state.lastIntake = saved.lastIntake;
  state.appliedRequirements = saved.appliedRequirements;
  byId("retry").disabled = !state.lastIntake;
  if (job.status !== "complete" || job.replacement || !saved.results?.length) {
    await viewJob(job, saved.appliedRequirements ?? readRequirements());
    return;
  }
  showJobStatus(job);
  await applyRequirements(job.id, saved.appliedRequirements ?? readRequirements());
  updateScreeningReview(job);
  byId("apply-filter").disabled = false;
  setOutcome("screening-next", "This role's saved batch is ready. Change the requirements to compare it again.");
}

async function viewJob(job, requirements, focusResults = false) {
  state.job = job.id;
  state.appliedRequirements = requirements;
  state.screenedResults = [];
  const session = state.session;
  byId("apply-filter").disabled = true;
  byId("match-summary").hidden = true;
  byId("screening-results-title").hidden = true;
  byId("screening-tab-row").hidden = true;
  byId("result-controls").hidden = true;
  state.matchFilter = "all";
  byId("results").replaceChildren();
  byId("screening-review").hidden = true;
  setOutcome("screening-next", "Reading CVs. Results will appear below.");
  for (let attempt = 0; attempt < 180; attempt++) {
    if (session !== state.session || job.id !== state.job) return;
    showJobStatus(job);
    if (job.status === "complete" && !job.replacement) {
      await applyRequirements(job.id, requirements);
      if (session !== state.session || job.id !== state.job) return;
      updateScreeningReview(job);
      byId("apply-filter").disabled = false;
      setOutcome("screening-next", "Review the matches below. To compare again, change Job requirements and apply them.");
      if (focusResults && !byId("screening").hidden) byId("screening-results-title").focus();
      await refreshEvents();
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
    if (session !== state.session) return;
    job = await api("/jobs/" + job.id);
  }
  throw new Error("The background job did not finish within the polling window.");
}

function resetPacket() {
  state.preparation = null;
  byId("packet").hidden = true;
  byId("packet").textContent = "Create blind packet";
  byId("packet-ready").hidden = false;
  byId("packet-comparison").hidden = true;
  byId("guest-row").hidden = true;
  byId("accept-offer").hidden = true;
  setSilicoStep(0, "Choose a candidate and check their bench availability.");
}

function setSilicoStep(active, instruction) {
  for (const [index, item] of Array.from(byId("silico-steps").children).entries()) {
    item.dataset.state = index < active ? "done" : index === active ? "current" : "pending";
    if (index === active) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  }
  setOutcome("silico-next", instruction);
}

function setBenchAction(next, canSwitch = false) {
  for (const button of document.querySelectorAll("[data-bench]")) button.hidden = button.dataset.bench !== "roll-offs" && button.dataset.bench !== next;
  byId("switch-pod").hidden = !canSwitch;
  byId("silico-placement").hidden = !canSwitch && next !== "reserve" && next !== "handoff";
}

function showBenchStatus(data) {
  byId("accept-offer").hidden = !data.interview_here || data.offer_here || data.blocked;
  byId("bench-state").dataset.error = "false";
  if (data.blocked || data.interview_elsewhere || data.interview_here || data.offer_here) {
    const label = data.blocked ? "Unavailable · offer accepted in another pod"
      : data.offer_here ? "Offer accepted in this pod"
      : data.interview_here ? "Interview requested in this pod" : "Interviewing in another pod · 48-hour review window";
    setOutcome("bench-state", label);
    return;
  }
  setOutcome("bench-state", data.available_in_days === 0 ? "Bench ERP · Available today"
    : Number.isInteger(data.available_in_days) ? "Bench ERP · Roll-off in " + data.available_in_days + " days"
    : data.simulator ? data.simulator + " · " + data.status + (data.reference ? " · " + data.reference : "")
    : "Tentative reservation · " + byId("silico-context").textContent);
}

function blindView(target, packet) {
  const list = node("ul");
  for (const excerpt of packet.evidence) list.append(node("li", excerpt));
  const experience = packet.experience_years == null ? "Experience unverified" : packet.experience_years + " years";
  const heading = node("h3", packet.profile + " · " + packet.focus + " · " + experience);
  if (target.id === "preview") {
    const evidence = node("details", undefined, "workflow-details");
    evidence.append(node("summary", "Read shortlist evidence"), list);
    target.replaceChildren(heading, evidence);
  } else {
    target.replaceChildren(node("h2", packet.brand), heading, list);
  }
  target.hidden = false;
}

if (guest) {
  byId("staff").hidden = true;
  byId("guest").hidden = false;
  api("/guest?token=" + encodeURIComponent(guest), { authenticate: false })
    .then(packet => {
      blindView(byId("guest-preview"), packet);
      byId("interview-form").hidden = false;
    })
    .catch(error => { byId("guest-preview").textContent = error.message; });
  byId("interview-form").addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.submitter;
    button.disabled = true;
    try {
      await api("/guest/interview", {authenticate: false, body: {token: guest, signal: byId("interview-signal").value}});
      byId("interview-form").hidden = true;
      byId("guest-response").textContent = "Interview requested. Your recruiter has been notified in the workbench.";
    } catch (error) {
      byId("guest-response").textContent = error.message;
      button.disabled = false;
    }
  });
} else {
  const launch = new URLSearchParams(location.search);
  const launchActor = launch.get("actor");
  const rememberedActor = lastScreeningActor();
  if (Array.from(byId("actor").options).some(option => option.value === rememberedActor)) {
    byId("actor").value = rememberedActor;
  }
  const validActor = Array.from(byId("actor").options).some(option => option.value === launchActor);
  if (launch.get("view") === "returns" && launchActor === "carbon-recruiter") {
    byId("actor").value = launchActor;
    showView("returns");
  }
  if (launch.get("view") === "carbon" && launchActor?.startsWith("carbon-") && validActor) {
    byId("actor").value = launchActor;
    showView("carbon");
  }
  if (validActor && /^[a-f0-9]{32}$/.test(launch.get("job") ?? "")) {
    byId("actor").value = launchActor;
    rememberScreening(launchActor, { job: launch.get("job"), pending: null, appliedRequirements: null });
    history.replaceState(null, "", "/");
  }
  byId("actor").addEventListener("change", selectRole);
  for (const button of document.querySelectorAll("[data-view]")) {
    button.addEventListener("click", () => openWorkflow(button.dataset.view));
  }
  action(byId("refresh"), refreshEvents);
  for (const [id, key] of [["ai-enabled", "enabled"], ["ai-failure", "failure"]]) {
    const input = byId(id);
    input.addEventListener("change", async () => {
      const wanted = input.checked;
      const session = state.session;
      input.disabled = true;
      try {
        await api("/ai-controls", { body: { [key]: wanted } });
        if (session === state.session) await refreshEvents();
      } catch (error) {
        if (session === state.session) { input.checked = !wanted; message(error.message, true); }
      } finally { input.disabled = false; }
    });
  }
  window.addEventListener("focus", () => {
    if (state.token) refreshEvents().catch(error => message(error.message, true));
  });
  byId("profile").addEventListener("change", () => {
    resetPacket();
    setBenchAction("roll-offs");
    byId("bench-state").hidden = true;
  });
  for (const button of byId("result-status").querySelectorAll("[data-match]")) {
    button.addEventListener("click", () => {
      state.matchFilter = button.dataset.match;
      renderResults();
    });
  }
  byId("result-order").addEventListener("change", renderResults);
  byId("cancel-job-choice").addEventListener("click", () => byId("job-choice-dialog").close());
  byId("job-choice-name").addEventListener("input", event => event.target.setCustomValidity(""));
  for (const position of jobChoices.positions) addPositionOption(position);
  action(byId("add-position"), () => {
    askJobChoice("Add position", "Position name", 80, name => {
      const selector = byId("job-preset");
      if (Array.from(selector.options).some(option => option.textContent.trim().toLowerCase() === name.toLowerCase())) {
        return "A position with this name already exists.";
      }
      const position = { name };
      jobChoices.positions.push(position);
      selector.value = addPositionOption(position).value;
      saveJobChoices();
      selector.dispatchEvent(new Event("change"));
    });
  });
  for (const picker of skillPickers) {
    const search = picker.querySelector("input[type=search]");
    search.addEventListener("input", () => renderSkillPicker(picker));
    search.addEventListener("keydown", event => {
      if (event.key === "Enter") event.preventDefault();
    });
  }
  resetSkillPickers();
  byId("years").addEventListener("input", () => {
    if (selectedCustomPosition() && state.screenedResults.length) renderResults();
  });
  byId("job-preset").addEventListener("change", () => {
    const value = byId("job-preset").value;
    const custom = selectedCustomPosition();
    const preset = custom ? custom.criteria ?? [0, "", ""] : requirementsPresets[value];
    byId("ai-job-description").value = "";
    if (preset) {
      [byId("years").value, byId("skills").value, byId("preferred-skills").value] = preset;
      resetSkillPickers();
    }
    byId("screening-position").textContent = byId("job-preset").selectedOptions[0].textContent;
    if (state.screenedResults.length) renderResults();
  });
  async function submitCvBatch(path, body) {
    const session = state.session;
    const actor = state.actor;
    let requirements;
    try {
      requirements = readRequirements();
    } catch (error) {
      byId("screening-settings").open = true;
      throw error;
    }
    const metadata = body instanceof FormData
      ? body.getAll("files").map(file => [file.name, file.size, file.lastModified].join(":")).sort()
      : [...(body.selected ?? [])].sort();
    const bytes = new TextEncoder().encode(JSON.stringify([path, metadata]));
    const signature = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
      value => value.toString(16).padStart(2, "0")).join("");
    if (session !== state.session) return;
    const pending = screeningStorage(actor).pending;
    const key = pending?.signature === signature ? pending.key : crypto.randomUUID();
    rememberScreening(actor, { pending: { key, signature }, appliedRequirements: requirements,
      fields: requirementFields.map(id => byId(id).value) });
    let job;
    try {
      job = await api(path, { body, key });
    } catch (error) {
      if (error.status >= 400 && error.status < 500) rememberScreening(actor, { pending: null });
      throw error;
    }
    if (screeningStorage(actor).pending?.key === key) rememberScreening(actor, { job: job.id, pending: null });
    if (session !== state.session) return;
    savePositionRequirements(requirements);
    if (job.cv_counts) showCvCounts(job.cv_counts);
    state.lastIntake = { path, body, key };
    byId("retry").disabled = false;
    if (body instanceof FormData) {
      byId("cv-files").value = "";
      byId("cv-upload-selection").hidden = true;
    }
    await viewJob(job, requirements, true);
  }
  byId("cv-files").addEventListener("change", event => {
    const count = event.target.files.length;
    byId("upload-cvs").disabled = !count;
    byId("cv-upload-selection").textContent = count === 1 ? "1 PDF selected" : count + " PDFs selected";
    byId("cv-upload-selection").hidden = !count;
  });
  byId("cv-upload").addEventListener("submit", async event => {
    event.preventDefault();
    const button = byId("upload-cvs");
    const files = byId("cv-files");
    if (button.disabled) return;
    const session = state.session;
    button.disabled = true;
    try {
      const selected = Array.from(files.files);
      const mb = 1024 * 1024;
      if (selected.length > 120) throw new Error("Choose up to 120 PDFs per batch.");
      if (selected.some(file => file.size > 3 * mb)) throw new Error("Each PDF can be at most 3 MB.");
      if (selected.reduce((total, file) => total + file.size, 0) > 30 * mb) {
        throw new Error("The upload exceeds 30 MB. Split it into smaller batches.");
      }
      const body = new FormData();
      for (const file of selected) body.append("files", file);
      await submitCvBatch("/batches/upload", body);
    } catch (error) {
      if (session === state.session) message(error.message, true);
    } finally {
      if (session === state.session) button.disabled = !files.files.length;
    }
  });
  action(byId("queue"), async () => {
    const selected = Array.from(document.querySelectorAll("#fixtures input:checked"), input => input.value);
    await submitCvBatch("/batches", { selected });
  });
  action(byId("select-all-cvs"), async () => {
    await submitCvBatch("/batches/workspace", {});
  });
  action(byId("retry"), async () => {
    const session = state.session;
    const requirements = readRequirements();
    const job = await api(state.lastIntake.path, state.lastIntake);
    if (session !== state.session) return;
    message("Same intake key returned job " + job.id.slice(0, 8));
    await viewJob(job, requirements);
  });
  byId("filter").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.job || byId("apply-filter").disabled) return;
    const session = state.session;
    const jobId = state.job;
    try {
      const requirements = readRequirements();
      if (!await applyRequirements(jobId, requirements)) return;
      savePositionRequirements(requirements);
      message("Compared the saved CV pages against the job requirements. No PDFs were read again.");
      await refreshEvents();
    } catch (error) {
      if (session === state.session && jobId === state.job) message(error.message, true);
    }
  });
  action(byId("finish-screening"), async () => {
    const session = state.session;
    const jobId = state.job;
    const measurement = await api("/jobs/" + state.job + "/complete-review", { body: {} });
    if (session !== state.session || jobId !== state.job) return;
    byId("screening-review").hidden = true;
    setOutcome("screening-next", "Screening review confirmed in " + measurement.duration_sec + " s from batch intake.");
    message("Screening stage measurement recorded.");
    await refreshEvents();
  });
  for (const button of document.querySelectorAll("[data-step]")) {
    action(button, () => applyCarbonStep(button.dataset.step));
  }
  action(byId("return-resubmit"), () => applyCarbonStep("resubmit"));
  action(byId("carbon-continue"), async () => {
    if (!state.carbonNext) return;
    const [step, actor] = state.carbonNext;
    if (state.actor === actor) await applyCarbonStep(step);
    else {
      byId("actor").value = actor;
      await selectRole();
      if (step === "resubmit" && state.actor === "carbon-recruiter") showView("returns");
    }
  });
  const rejectDialog = byId("carbon-reject-dialog");
  const rejectReason = byId("carbon-reject-reason");
  const rejectForm = byId("carbon-reject-form");
  byId("carbon-reject").addEventListener("click", () => {
    const [step, approver] = state.carbonNext ?? [];
    if (!rejectionActions[step] || state.actor !== approver) return;
    rejectForm.dataset.step = step;
    byId("carbon-reject-title").textContent = rejectionActions[step];
    byId("carbon-reject-error").hidden = true;
    rejectReason.value = "";
    rejectDialog.showModal();
    rejectReason.focus();
  });
  byId("carbon-reject-cancel").addEventListener("click", () => rejectDialog.close());
  rejectForm.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = rejectForm.querySelector('button[type="submit"]');
    if (submit.disabled) return;
    const reason = rejectReason.value.trim();
    if (!reason) {
      setOutcome("carbon-reject-error", "Enter a reason before rejecting.");
      return;
    }
    submit.disabled = true;
    try {
      await applyCarbonStep("reject-" + rejectForm.dataset.step, { reason });
      rejectDialog.close();
      byId("carbon-continue").focus();
    } catch (error) {
      setOutcome("carbon-reject-error", error.message);
    } finally {
      submit.disabled = false;
    }
  });
  action(byId("carbon-check-gate"), async () => {
    const offer = state.carbonRow?.stage === "awaiting branch";
    const proof = byId("carbon-proof");
    try {
      await api("/carbon/" + (offer ? "offer" : "onboard"), { body: { check_only: true } });
      proof.dataset.error = "false";
      setOutcome("carbon-proof", "The stage is now eligible. The check did not advance the requisition.");
    } catch (error) {
      if (error.status !== 409) throw error;
      proof.dataset.error = "false";
      const decision = offer ? "Branch approval is pending." : "Risk clearance is pending.";
      setOutcome("carbon-proof", "Blocked by the server (HTTP 409). " + decision);
    }
    await refreshCarbon();
  });
  action(byId("carbon-check-role"), async () => {
    try {
      await api("/carbon/branch", { body: { check_only: true } });
    } catch (error) {
      if (error.status !== 403) throw error;
      byId("carbon-proof").dataset.error = "false";
      setOutcome("carbon-proof", "Blocked by the server (HTTP 403). Only the branch manager can approve.");
    }
  });
  action(byId("carbon-retry-handoff"), async () => {
    const reference = state.carbonRow?.payroll_reference;
    if (!reference) return;
    const row = await applyCarbonStep("handoff");
    if (!row) return;
    const same = row.payroll_reference === reference;
    byId("carbon-proof").dataset.error = String(!same);
    setOutcome("carbon-proof", same ? "Retry reused receipt " + reference + "."
      : "Retry returned a different receipt. Check the payroll history.");
  });
  window.setInterval(() => {
    if (document.hidden || byId("actor").disabled || state.tenant !== "carbon") return;
    if (byId("carbon").hidden && byId("returns").hidden && state.actor !== "carbon-recruiter") return;
    refreshCarbon().catch(error => message(error.message, true));
  }, 2000);
  action(byId("packet"), async () => {
    const profile = byId("profile").value;
    if (!state.preparation) {
      const session = state.session;
      const result = await api("/blind-packet/start", { body: { profile } });
      if (session !== state.session || byId("profile").value !== profile) return;
      state.preparation = { id: result.preparation, phase: "started" };
    }
    const preparation = state.preparation;
    const packet = await api("/blind-packet", { body: { profile, preparation: preparation.id } });
    if (preparation !== state.preparation) return;
    blindView(byId("preview"), packet.preview);
    renderFacts("staff-packet", [
      ["Synthetic name", packet.staff_preview.name], ["Contact", packet.staff_preview.contact],
      ["Private pod note", packet.staff_preview.pod_note ?? "No note for this pod"],
    ]);
    byId("packet-comparison").hidden = false;
    preparation.packetId = packet.packet_id;
    byId("revoke-guest").hidden = false;
    byId("guest-link").href = packet.guest_path;
    byId("expired-guest-link").href = packet.expired_guest_path;
    byId("guest-row").hidden = false;
    preparation.phase = "generated";
    byId("packet").hidden = true;
    setSilicoStep(2, "Open the signed guest view to check what the client can see, then mark the preview reviewed.");
    byId("client-preview-title").focus();
    await refreshEvents();
  });
  action(byId("revoke-guest"), async () => {
    const prep = state.preparation;
    if (!prep?.packetId) return;
    await api("/blind-packet/" + prep.packetId + "/revoke", {body: {}});
    if (state.preparation !== prep) return;
    byId("guest-row").hidden = true;
    byId("revoke-guest").hidden = true;
    message("Guest access revoked.");
    await refreshEvents();
  });
  action(byId("accept-offer"), async () => {
    const profile = byId("profile").value;
    const session = state.session;
    await api("/bench/accept-offer", {body: {profile}});
    if (session !== state.session || byId("profile").value !== profile) return;
    byId("accept-offer").hidden = true;
    setOutcome("bench-state", "Offer accepted. Other pods can no longer submit this candidate.");
    setBenchAction("handoff", true);
    await refreshEvents();
  });
  action(byId("packet-ready"), async () => {
    const preparation = state.preparation;
    if (preparation?.phase !== "generated") return;
    const measurement = await api("/blind-packet/complete", { body: { preparation: preparation.id } });
    if (preparation !== state.preparation) return;
    preparation.phase = "complete";
    byId("packet-ready").hidden = true;
    setBenchAction("reserve");
    setSilicoStep(3, "Reserve the candidate in this pod. Then switch pods to show that both can reserve tentatively.");
    message("Shortlist confirmed in " + measurement.duration_sec + " s.");
    document.querySelector('[data-bench="reserve"]').focus();
    await refreshEvents();
  });
  action(byId("switch-pod"), async () => {
    const profile = byId("profile").value;
    byId("actor").value = state.actor === "silico-us" ? "silico-eu" : "silico-us";
    await selectRole();
    if (profile !== byId("profile").value) {
      setOutcome("bench-state", "The earlier candidate is outside this pod's roster.");
      return;
    }
    const session = state.session;
    const data = await api("/bench/roll-offs", { body: { profile } });
    if (session !== state.session || profile !== byId("profile").value) return;
    showBenchStatus(data);
    if (data.blocked) {
      setBenchAction(null, true);
      setSilicoStep(5, "Submission blocked. Choose another candidate.");
    } else if (data.placed_here) {
      setBenchAction(null, true);
      setSilicoStep(5, "The placement has been confirmed in this pod.");
    } else if (data.reserved) {
      setBenchAction("handoff", true);
      setSilicoStep(4, data.status === "confirmed placement"
        ? "This pod had a tentative reservation. Try to confirm it to see the collision check."
        : "This pod has a tentative reservation. You can confirm placement here.");
      document.querySelector('[data-bench="handoff"]').focus();
    } else {
      setBenchAction("reserve");
      setSilicoStep(3, "Reserve the same candidate in this pod.");
      document.querySelector('[data-bench="reserve"]').focus();
    }
  });
  for (const button of document.querySelectorAll("[data-bench]")) {
    action(button, async () => {
      const profile = byId("profile").value;
      const session = state.session;
      try {
        const data = await api("/bench/" + button.dataset.bench, { body: { profile } });
        if (session !== state.session || profile !== byId("profile").value) return;
        showBenchStatus(data);
        if (button.dataset.bench === "roll-offs") {
          setBenchAction(null);
          if (data.blocked || data.status === "confirmed placement") {
            byId("packet").hidden = true;
            setBenchAction(null, true);
            setSilicoStep(5, "This candidate is unavailable for a new submission.");
            return;
          }
          if (data.offer_here || data.interview_here) {
            byId("packet").hidden = true;
            setBenchAction(data.offer_here ? "handoff" : null, true);
            setSilicoStep(3, data.offer_here ? "Confirm placement after onboarding is agreed." : "Record acceptance only after the candidate accepts an offer.");
            return;
          }
          if (state.preparation?.packetId) {
            setBenchAction(data.reserved ? "handoff" : "reserve", true);
            return;
          }
          byId("packet").hidden = false;
          setSilicoStep(1, "Create the blind packet for the selected candidate.");
          byId("packet").focus();
        } else if (button.dataset.bench === "reserve") {
          setBenchAction("handoff", true);
          setSilicoStep(3, "Tentative reservation saved. Switch pods to make a second tentative reservation, or confirm one placement.");
          byId("switch-pod").focus();
        } else {
          setBenchAction(null, true);
          setSilicoStep(4, "Placement confirmed. Switch to the other pod and try to confirm its tentative reservation.");
          byId("switch-pod").focus();
        }
        message("Bench simulator updated.");
      } catch (error) {
        if (session !== state.session || profile !== byId("profile").value) return;
        byId("bench-state").dataset.error = "true";
        setOutcome("bench-state", error.status === 409 ? "HTTP 409 · " + error.message : error.message);
        if (error.status === 409 && error.message.includes("confirmed placement")) {
          setBenchAction(null, true);
          setSilicoStep(5, "The second placement is blocked. The candidate stays assigned to the first confirmed placement.");
        }
        throw error;
      } finally { await refreshEvents(); }
    });
  }
  selectRole();
}
