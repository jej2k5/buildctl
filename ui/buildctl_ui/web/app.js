"use strict";
// buildctl console. Renders the kernel's read model; pulls levers through the console server,
// which runs the buildctl CLI. Nothing here decides what is allowed: the model's levers do.

const S = {
  token: "", model: null, fingerprint: "", route: { view: "plan", arg: null },
  tab: {}, open: {}, typed: {}, results: {}, stamps: {}, busy: {},
  audit: [], auditSeq: 0, ledger: { phase: "", event: "" },
  cells: {}, trustDiff: null, trustDiffKey: "", artifact: null, error: null,
  activity: null, activityKey: "", recordRow: null, decision: { answer: "" },
  newActivityRows: new Set(), renderedHeartbeat: null, serverClock: null,
  docs: null, docsKey: "", docOpen: {},
  drafts: null, draftsKey: "", draftRun: "", draftMilestone: "",
  skills: null, skillsKey: "", skillAdd: {}, skillBusy: "", skillMsg: null, skillFilter: "",
};
const SKILL_ROLES = [["implementer", "Implementer"], ["reviewer", "Reviewer"], ["documenter", "Documenter"]];
const PRIMARY = ["start", "recover", "pause", "resume", "approve", "decide", "grant", "retry", "reconcile-accept", "reconcile-retry"];
const STOP_LEVERS = ["approve", "decide", "grant", "retry", "reconcile-accept", "reconcile-retry", "recover"];
const openBriefs = new Set();
// The decide lever carries the operator's ruling: one of these answers, and text for "own".
const ANSWERS = [
  { id: "finding-stands", label: "The finding stands", hint: "Codex makes the changes the findings require." },
  { id: "code-stands", label: "The code stands", hint: "The findings close. The phase is reviewed once more, then commits." },
  { id: "own", label: "My own ruling", hint: "Codex implements what you write below." },
];
const SIDES = { implementer: "Codex, for the code", reviewer: "Claude, for the findings" };
const SETUP_LEVERS = ["trust", "isolation", "auth", "bootstrap"];
// Internal values as the operator reads them. The values themselves never change.
const STEP_WORDS = { pending: "not started", clone_completed: "mid-phase", committed: "committed, not merged" };
const stepWords = (step) => STEP_WORDS[step] || String(step || "").replace(/_/g, " ");
const OP_STATUS_WORDS = { started: "running", completed: "finished", failed: "failed", unknown: "may or may not have finished", pending: "not started" };
const FINDING_STATUS_WORDS = { open: "open", still_open: "still open", unverified: "reviewer couldn't tell", resolved: "fixed", superseded: "replaced", operator_accepted: "you accepted it" };
const TREATMENT_WORDS = { fix: "fix now", debt: "fix later", debate: "debate", human: "needs you", accept_risk: "reviewer suggests accepting the risk" };
const VERDICT_WORDS = { PASS: "passed it", REMEDIATE: "asked for fixes", DEBATE: "wants a debate", HUMAN_ESCALATION: "wants you to decide" };
function opWords(kind) {
  const k = String(kind || "");
  let m;
  if (k === "implement") return "implementing";
  if ((m = k.match(/^remediate-(\d+)$/))) return `fix round ${m[1]}`;
  if ((m = k.match(/^review-(\d+)$/))) return `review ${m[1]}`;
  if ((m = k.match(/^document-(\d+)-(\d+)$/))) return `docs pass ${Number(m[2]) + 1}`;
  if ((m = k.match(/^debate-(\d+)-turn-(\d+)$/))) return `debate ${m[1]}, turn ${m[2]}`;
  if (k.startsWith("gate") || k.startsWith("doc-gate")) return "tests";
  return k.replace(/[-_]/g, " ");
}
const CONFIG_SOURCE_WORDS = { "trusted snapshot": "pinned copy", "working tree (untrusted)": "working tree, not pinned yet" };
const configSource = (source) => CONFIG_SOURCE_WORDS[source] || source || "unreadable";
const EVENT_WORDS = {
  agent_record_closed: "agent record closed", checkpoint_approved: "checkpoint approved", checkpoint_reissued: "checkpoint set again",
  clone_completed: "workspace ready", debate_decided: "debate decided", debate_outcome: "debate ended", documentation_gates_failed: "docs checks failed",
  documentation_remediation: "docs sent back", documentation_scope_violation: "docs writer changed other files", evidence_pruned: "old records removed",
  evidence_sealed: "records sealed", extra_attempt_consumed: "extra try used", findings_deferred: "findings put off", findings_restored: "findings brought back",
  human_escalation: "stopped", interactive_debate_consumed: "debate result used", operation_completed: "agent call finished",
  operation_failed: "agent call failed", operation_reconciled: "unfinished call settled", operation_started: "agent call started", paused: "paused",
  phase_committed: "phase committed", phase_completed: "phase cleared", phase_failed: "phase failed", phase_rejected: "phase rejected",
  phase_reopened: "phase reopened", phase_result_refused: "implementer result refused", phase_started: "phase started", request_accepted: "request accepted",
  request_terminal: "request finished", resumed: "resumed", retry_authorized: "retry allowed", review_format_rejected: "review rejected as malformed",
  review_reduced: "review decided", stale_run_recovered: "dead run recovered", state_saved: "state saved",
};
const eventWords = (type) => EVENT_WORDS[type] || String(type || "").replace(/_/g, " ");
const ASPECT_WORDS = { danger: "stopped", caution: "waiting for you", clear: "clear", unknown: "may not have finished", occupied: "in progress", pending: "not started" };

// ---------- utilities ----------
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sig = (aspect, label, cls = "") =>
  `<svg class="sig ${cls}" role="img" aria-label="${esc(label || ASPECT_WORDS[aspect] || aspect)}"><use href="#sig-${aspect}"/></svg>`;
const ico = (name, cls = "ico") => `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const short = (value, n = 12) => (value ? String(value).slice(0, n) : "none");
const money = (value) => `$${Number(value || 0).toFixed(2)}`;
const pad = (n) => String(n).padStart(2, "0");

function ago(iso) {
  if (!iso) return "never";
  const seconds = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ago`;
  return `${Math.floor(seconds / 86400)}d ${Math.floor((seconds % 86400) / 3600)}h ago`;
}
function span(fromIso, toIso) {
  const ms = Math.max(0, (toIso ? Date.parse(toIso) : Date.now()) - Date.parse(fromIso));
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h}h ${pad(m)}m` : `${m}m ${pad(s % 60)}s`;
}
function clock(iso, seconds = true) {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}${seconds ? ":" + pad(d.getSeconds()) : ""}`;
}
function day(iso) {
  return new Date(iso).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
function announce(text) { $("#announce").textContent = text; }

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "X-Buildctl-Token": S.token, ...(options.body ? { "Content-Type": "application/json" } : {}) },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok && !(response.status === 409 && body.command)) {
    const error = new Error(body.error || `HTTP ${response.status}`);
    error.status = response.status; error.body = body;
    throw error;
  }
  return { status: response.status, body };
}

// ---------- model ----------
function phaseByNumber(n) { return S.model.phases.find((p) => p.number === n); }
function leverKey(lever) {
  const i = lever.argv.indexOf("--operation");
  return i >= 0 ? `${lever.action}:${lever.argv[i + 1]}` : lever.action;
}
function leverNumber(lever) { return lever.number; }
function leverOperation(lever) { const i = lever.argv.indexOf("--operation"); return i >= 0 ? lever.argv[i + 1] : null; }

function buildAspect(m) {
  const st = m.state;
  if (m.state_error || !m.audit.ok) return { aspect: "danger", word: "State unreadable", sub: m.state_error || m.audit.error };
  if (!m.bootstrapped) return { aspect: "pending", word: "Not set up", sub: "finish setup to create the build" };
  if (heartbeatStatus(m.heartbeat) === "stopped_responding") {
    return { aspect: "unknown", word: heartbeatMessage(m.heartbeat), sub: HEARTBEAT_WORDS.status_hint };
  }
  const unknown = (m.levers || []).some((l) => l.action === "reconcile-retry");
  const where = st.current_phase != null ? `phase ${st.current_phase}` : "";
  if (st.status === "running" && m.lock.held) {
    const current = m.current ? `phase ${m.current.number} · ${stepWords(m.current.step)}` : "";
    return { aspect: "occupied", word: "Running", sub: current };
  }
  if (st.status === "running") return { aspect: "unknown", word: "Run died", sub: "no buildctl process is running it" };
  if (unknown) return { aspect: "unknown", word: "Unfinished agent call", sub: where };
  if (st.pending_approval || m.escalation?.aspect === "caution") return { aspect: "caution", word: "Waiting for you", sub: where };
  if (st.status === "human_escalation" || st.status === "failed") return { aspect: "danger", word: "Stopped", sub: where };
  if (st.status === "paused") return { aspect: "caution", word: "Paused", sub: "no new work starts" };
  if (st.status === "complete") return { aspect: "clear", word: "Complete", sub: `${st.completed_phases.length} phases` };
  return { aspect: "clear", word: "Ready", sub: `${m.phases.length - st.completed_phases.length} phases to run` };
}

// ---------- shell ----------
function renderBar(m) {
  document.body.classList.toggle("is-draft", !!m.draft);
  if (m.draft) return renderDraftBar(m);
  const repoName = m.repo.path.split("/").filter(Boolean).pop();
  $("#bar-repo").innerHTML = `<strong>${esc(repoName)}</strong><span>${esc(m.repo.branch || "detached")} @ ${esc(short(m.repo.head_sha, 7))}</span>`;
  const a = buildAspect(m);
  $("#bar-aspect").innerHTML = `${sig(a.aspect, a.word, "lg")}<span><b>${esc(a.word)}</b><br><span class="mono">${esc(a.sub || "")}</span></span>`;
  const spent = m.budget.spent_today, limit = m.budget.limit || 0;
  const ratio = limit ? Math.min(1, spent / limit) : 0;
  const iso = m.isolation;
  const isoAspect = iso.fresh ? "clear" : iso.verified_at ? "caution" : "danger";
  const lock = m.lock.held ? `pid ${m.lock.pid}` : "free";
  $("#bar-facts").innerHTML = `
    ${m.demo ? `<div><dd><span class="demo-flag" title="Synthetic state written by buildctl-ui --demo">DEMO BUILD</span></dd></div>` : ""}
    <div><dt>Budget used today</dt><dd>${money(spent)} <span class="muted">of ${money(limit)}</span></dd>
      <span class="meter ${ratio > 0.95 ? "over" : ratio > 0.75 ? "hot" : ""}" role="img" aria-label="${Math.round(ratio * 100)} percent of the daily limit"><i data-w="${ratio}"></i></span></div>
    <div class="opt"><dt>Sandbox</dt><dd>${sig(isoAspect, iso.fresh ? "checked" : "not checked")} ${iso.verified_at ? esc(ago(iso.verified_at)) : "never checked"}</dd></div>
    <div class="opt"><dt>Pinned</dt><dd>${sig(m.trust.ok ? "clear" : "danger", m.trust.ok ? "pinned" : "not pinned")} ${m.trust.ok ? `<code>${esc(short(m.trust.governance_sha, 8))}</code>` : "not pinned"}</dd></div>
    <div><dt>Lock</dt><dd>${m.lock.held ? sig("occupied", "held") : ""}${esc(lock)}</dd></div>`;
  for (const i of document.querySelectorAll(".meter i")) i.style.width = `${Number(i.dataset.w) * 100}%`;

  const flag = $("#stop-flag");
  flag.hidden = !m.escalation;
  const waiting = m.escalation?.aspect === "caution";
  flag.className = `rail-flag ${waiting ? "caution" : ""}`;
  flag.setAttribute("aria-label", m.escalation ? `${waiting ? "waiting for you" : "stopped"}: ${m.escalation.meaning}` : "");
  const drafts = $("#drafts-flag");
  drafts.hidden = !m.drafts_waiting;
  drafts.setAttribute("aria-label", m.drafts_waiting ? `${m.drafts_waiting} drafts waiting for you` : "");
  const root = m.control_root.split("/").filter(Boolean);
  $("#rail-foot").innerHTML = `<span title="${esc(m.control_root)}">State in <code>…/${esc(root.slice(-2).join("/"))}</code></span>`;
  for (const link of document.querySelectorAll(".rail a")) {
    if (link.dataset.route === S.route.view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${a.word}${a.sub && a.aspect !== "clear" ? ` · ${a.sub}` : ""} · buildctl`;
}

// ---------- the phase line ----------
function renderLine(m) {
  const phases = m.phases;
  if (!phases.length) return `<div class="line empty"><p>No phases: build.yaml could not be read.</p></div>`;
  const W = Math.max(300, ($("#main")?.clientWidth || 1100) - 66);
  const narrow = W < 600;
  const left = 14, right = 14, trackY = 92;
  // The cleared stretch from phase 0 collapses into one counted segment, so the live part of
  // the line and its milestones always fit.
  let cleared = 0;
  while (cleared < phases.length && phases[cleared].aspect === "clear") cleared++;
  const collapse = cleared >= 3;
  const units = collapse ? 4 : 0;
  const rest = phases.slice(collapse ? cleared : 0);
  const unitW = (W - left - right) / (units + rest.length);
  const current = phases.find((p) => !["clear", "pending"].includes(p.aspect));
  const parts = [];
  let x = left;
  if (collapse) {
    const x1 = x + units * unitW;
    parts.push(`<line class="track-done" x1="${x}" y1="${trackY}" x2="${x1 - 1.5}" y2="${trackY}"/>`);
    parts.push(`<line class="joint" x1="${x}" y1="${trackY - 6}" x2="${x}" y2="${trackY + 6}"/>`);
    parts.push(`<text class="num on" x="${(x + x1) / 2}" y="${trackY - 12}" text-anchor="middle">${phases[0].number}–${phases[cleared - 1].number} clear</text>`);
    parts.push(`<rect class="hit" x="${x}" y="${trackY - 16}" width="${x1 - x}" height="32" tabindex="0" role="link" data-goto="#/phases"
      aria-label="Phases ${phases[0].number} to ${phases[cleared - 1].number}, ${cleared} clear"><title>${cleared} phases clear</title></rect>`);
    x = x1;
  }
  const glyphSize = unitW < 12 ? 10 : 14;
  let station = 0;
  rest.forEach((p, i) => {
    const x0 = x + i * unitW, x1 = x0 + unitW;
    const aspect = p.aspect === "occupied" && m.heartbeat?.phase === p.number
      && heartbeatStatus(m.heartbeat) === "stopped_responding" ? "unknown" : p.aspect;
    const cls = aspect === "clear" ? "track-done" : aspect === "pending" ? "track-todo" : `track-${aspect}`;
    parts.push(`<line class="${cls}" x1="${x0 + 1.5}" y1="${trackY}" x2="${x1 - 1.5}" y2="${trackY}"/>`);
    parts.push(`<line class="joint" x1="${x0}" y1="${trackY - 6}" x2="${x0}" y2="${trackY + 6}"/>`);
    if (p.checkpoint) {
      const approvedOrPast = p.aspect === "clear" || (p === current && !m.state.pending_approval);
      const aspect = p === current && m.state.pending_approval ? "caution" : approvedOrPast ? "clear" : "danger";
      parts.push(`<line class="post" x1="${x0 + 1}" y1="${trackY - 7}" x2="${x0 + 1}" y2="${trackY - 34}"/>`);
      parts.push(`<use href="#sig-${aspect}" x="${x0 + 1 - glyphSize / 2}" y="${trackY - 34 - glyphSize}" width="${glyphSize}" height="${glyphSize}"/>`);
    }
    const every = narrow ? 10 : 5;
    if (p.number % every === 0 || p === current || i === rest.length - 1) {
      parts.push(`<text class="num ${p === current ? "on" : ""}" x="${x0 + unitW / 2}" y="${trackY + 22}" text-anchor="middle">${p.number}</text>`);
    }
    for (const name of p.milestones) {
      const y = trackY + 40 + (station % 2) * 14;
      parts.push(`<rect class="station-mark" x="${x1 - 5}" y="${trackY - 5}" width="10" height="10"/>`);
      if (station % 2) parts.push(`<line class="joint" x1="${x1}" y1="${trackY + 8}" x2="${x1}" y2="${y - 22}"/>`);
      parts.push(`<text class="station" x="${x1}" y="${y}" text-anchor="middle">${esc(name.toUpperCase())} · ${p.number}</text>`);
      station++;
    }
    parts.push(`<rect class="hit" x="${x0}" y="${trackY - 16}" width="${unitW}" height="32" tabindex="0" role="link" data-phase="${p.number}"
      aria-label="Phase ${p.number}, ${esc(p.name)}, ${ASPECT_WORDS[p.aspect]}"><title>${p.number} · ${esc(p.name)} · ${ASPECT_WORDS[p.aspect]}${p.cost_summary?.calls ? ` · ${costLine(p.cost_summary)}` : ""}</title></rect>`);
  });
  parts.push(`<line class="joint" x1="${W - right}" y1="${trackY - 6}" x2="${W - right}" y2="${trackY + 6}"/>`);
  if (current) {
    const i = rest.indexOf(current);
    const mid = x + i * unitW + unitW / 2;
    const half = Math.min(170, W / 2 - 4);
    const anchorX = Math.min(Math.max(mid, half), W - half);
    const op = currentOperation(m);
    const name = current.name;
    parts.push(`<line class="post" x1="${mid}" y1="34" x2="${mid}" y2="${trackY - (collapse ? 26 : 10)}" stroke-dasharray="2 3"/>`);
    parts.push(`<text class="here" x="${anchorX}" y="14" text-anchor="middle">${current.number} · ${esc(name)}</text>`);
    parts.push(`<text class="here-sub" x="${anchorX}" y="28" text-anchor="middle">${esc(ASPECT_WORDS[current.aspect])} · attempt ${current.attempts}${op ? ` · ${esc(opWords(op.kind))}` : ""}</text>`);
  }
  return `<figure class="line" aria-label="Progress: ${m.state.completed_phases.length} of ${phases.length} phases clear">
    <svg viewBox="0 0 ${W} 160" width="${W}" height="160">${parts.join("")}</svg>
    <figcaption class="line-legend">
      <span>${sig("clear")} clear</span><span>${sig("occupied")} in progress</span><span>${sig("caution")} waiting for you</span>
      <span>${sig("danger")} stopped, or a checkpoint not yet approved</span><span>${sig("unknown")} may not have finished</span>
      <span>A post before a phase is a checkpoint. Squares on the line are milestones.</span>
    </figcaption></figure>`;
}

function currentOperation(m) {
  const n = m.state.current_phase;
  if (n == null) return null;
  // State stores operations keyed by id, so they arrive alphabetically; "last" means last to start.
  const ops = (phaseByNumber(n)?.operations || []).slice().sort((a, b) => String(a.started_at || "").localeCompare(String(b.started_at || "")));
  return ops.find((o) => o.status === "started") || ops.find((o) => o.status === "unknown") || ops[ops.length - 1] || null;
}

// ---------- levers ----------
function renderLevers(levers, { emptyText = "No actions apply here." } = {}) {
  if (!levers.length) return `<div class="interlock"><p class="empty">${esc(emptyText)}</p></div>`;
  return `<div class="interlock">${levers.map(renderLever).join("")}</div>`;
}

function buttonLabel(lever) {
  return { approve: "Review and approve…", decide: "Decide…", grant: "Allow…", "reconcile-accept": "Keep output…", "reconcile-retry": "Run again…", trust: "Pin this commit…" }[lever.action] || lever.label;
}

function renderLever(lever) {
  const key = leverKey(lever);
  const blocked = lever.conditions.filter((c) => c.held === false);
  const locked = !lever.enabled;
  const busy = S.busy[key];
  const opens = lever.confirm || lever.action === "decide";
  const button = `<button class="btn ${opens ? "quiet" : ""} ${busy ? "busy" : ""}" data-lever="${esc(key)}"
      ${locked ? `disabled aria-describedby="lock-${esc(key)}"` : ""} ${S.open[key] ? 'aria-expanded="true"' : opens ? 'aria-expanded="false"' : ""}>
      ${busy ? "Running…" : esc(buttonLabel(lever))}</button>`;
  const conds = lever.conditions.length ? `<ul class="conds">${lever.conditions.map((c) => {
    const aspect = c.held === true ? "clear" : c.held === false ? "danger" : "unknown";
    const word = c.held === true ? "yes" : c.held === false ? "no" : "checked when the agent starts";
    return `<li class="${c.held === false ? "blocked" : ""}">${sig(aspect, word)}<span>${esc(c.label)}</span><span class="detail">${esc(c.detail || "")}</span></li>`;
  }).join("")}</ul>` : "";
  const note = locked ? `<p class="lock-note" id="lock-${esc(key)}">${ico("lock")}Not available until ${blocked.length === 1 ? "this is true" : "these are true"}: ${esc(blocked.map((c) => c.label.charAt(0).toLowerCase() + c.label.slice(1)).join("; "))}.</p>` : "";
  const tags = [lever.spends ? `<span class="tag">paid</span>` : "", lever.detached ? `<span class="tag">keeps running in the background</span>` : ""].join(" ");
  return `<article class="lever ${locked ? "locked" : ""}" id="lever-${esc(key)}">
    <div class="lever-plate"><b aria-label="Action ${leverNumber(lever)}">${pad(leverNumber(lever))}</b>${locked ? ico("lock") : ""}</div>
    <div class="lever-body">
      <div class="lever-head"><div><h3>${esc(lever.label)} ${tags}</h3><p>${esc(lever.summary)}</p></div>${button}</div>
      ${conds}${note}${S.open[key] && lever.enabled ? (lever.action === "decide" ? renderDecision(key) : renderCeremony(lever, key)) : ""}${renderResult(key)}
    </div></article>`;
}

function ceremonyMatches(c, typed) {
  if (c.kind === "phase_cost") {
    const amount = Number(typed);
    return /^(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$/.test(typed.trim()) && Number.isFinite(amount) && amount > 0;
  }
  const want = c.length ? String(c.value).slice(0, c.length) : String(c.value);
  return typed.trim().toLowerCase() === want.toLowerCase();
}

function renderCeremony(lever, key) {
  const c = lever.confirm;
  const value = String(c.value);
  const want = c.length ? value.slice(0, c.length) : value;
  const evidence = c.kind === "tree_hash" || c.kind === "sha"
    ? `<mark>${esc(want)}</mark>${esc(value.slice(want.length))}` : `<mark>${esc(value)}</mark>`;
  const typed = S.typed[key] || "";
  const match = ceremonyMatches(c, typed);
  const what = { tree_hash: "Tree hash you are approving", sha: "Commit to pin", phase: "Phase", phase_cost: "Phase", operation: "Agent call" }[c.kind] || "What you are confirming";
  const sign = c.kind === "phase_cost" ? "Approve" : { approve: "Approve", grant: "Allow one extra try", trust: "Pin this commit", "reconcile-accept": "Keep output", "reconcile-retry": "Run again" }[lever.action] || "Confirm";
  const invalid = c.kind === "phase_cost" ? "Enter a dollar amount greater than zero." : "Doesn't match yet.";
  return `<div class="ceremony" role="group" aria-label="Confirm ${esc(lever.label)}">
    <div><div class="muted">${esc(what)}</div><div class="evidence">${evidence}</div></div>
    <div class="ceremony-row">
      <div class="field"><label for="typed-${esc(key)}">${esc(c.prompt)}</label>
        <input id="typed-${esc(key)}" data-typed="${esc(key)}" value="${esc(typed)}" autocomplete="off" spellcheck="false"
          ${c.kind === "phase_cost" ? 'inputmode="decimal"' : ""} aria-invalid="${typed && !match ? "true" : "false"}" aria-describedby="hint-${esc(key)}">
        <span class="hint" id="hint-${esc(key)}">${typed && !match ? invalid : "If anything changes before you confirm, buildctl refuses it."}</span></div>
      <button class="btn sign" data-sign="${esc(key)}" ${match ? "" : "disabled"}>${esc(sign)}</button>
      <button class="btn quiet" data-cancel="${esc(key)}">Cancel</button>
    </div></div>`;
}

function decisionReady() {
  const answer = S.decision.answer;
  return Boolean(answer) && (answer !== "own" || (S.typed["decide-text"] || "").trim().length > 0);
}

function renderDecision(key) {
  const text = S.typed["decide-text"] || "";
  const own = S.decision.answer === "own";
  return `<div class="ceremony" role="group" aria-label="Decide the debate">
    <fieldset class="answers"><legend>Your ruling</legend>
      ${ANSWERS.map((a) => `<label class="answer"><input type="radio" name="decide-answer" data-answer="${a.id}" ${S.decision.answer === a.id ? "checked" : ""}>
        <span><b>${esc(a.label)}</b><span class="hint">${esc(a.hint)}</span></span></label>`).join("")}
    </fieldset>
    <div class="field"><label for="typed-decide-text">${own ? "Your ruling" : "A note for the record (optional)"}</label>
      <textarea id="typed-decide-text" data-typed="decide-text" rows="4" spellcheck="true">${esc(text)}</textarea>
      <span class="hint">It's saved as a decision record marked "Decided by: operator". If the build moves on before you confirm, buildctl refuses it.</span></div>
    <div class="ceremony-row">
      <button class="btn sign" data-sign="${esc(key)}" ${decisionReady() ? "" : "disabled"}>Record my decision</button>
      <button class="btn quiet" data-cancel="${esc(key)}">Cancel</button>
    </div></div>`;
}

function debatePanel(d) {
  const proposal = (p) => p ? `<div class="proposal"><span class="muted">Proposes</span> ${esc(p.decision)}
    <ul>${(p.finding_dispositions || []).map((f) => `<li><code>${esc(short(f.finding_id))}</code> ${esc(String(f.disposition || "").replace(/_/g, " "))}</li>`).join("")}</ul></div>` : "";
  const findings = d.findings.length ? `<h3>Debated findings</h3><ul class="debated">${d.findings.map((f) =>
    `<li><b>${esc(f.severity)}</b> <code>${esc(f.path)}</code> ${esc(f.claim)}${f.rationale ? `<br><span class="muted">Why:</span> ${esc(f.rationale)}` : ""}<br><span class="muted">Asks for:</span> ${esc(f.required_change)}</li>`).join("")}</ul>` : "";
  const turns = d.turns.map((t) => `<li class="turn ${esc(t.side)}"><div class="turn-head"><b>Turn ${t.turn}</b> ${esc(SIDES[t.side] || t.side)}${t.accepted ? ` <span class="tag">accepted the proposal</span>` : ""}</div>
    <p class="argument">${esc(t.argument)}</p>${proposal(t.proposal)}</li>`).join("");
  const state = d.awaiting_decision
    ? (d.interactive ? "The review sent these findings to a debate. Decide under What you can do." : "The agents didn't agree. Decide under What you can do.")
    : d.answer ? `You decided: ${esc((ANSWERS.find((a) => a.id === d.answer) || {}).label || d.answer)}.` : "";
  const record = d.interactive ? "" : `<h3>Debate ${d.number}</h3><ol class="turns">${turns}</ol>
    <p class="muted">The agents' own words. Each turn is also under What agents did.</p>`;
  return `<div class="panel-pad">${state ? `<p>${state}</p>` : ""}${findings}${record}</div>`;
}

function renderResult(key, { stamp: withStamp = true } = {}) {
  const stamp = withStamp && S.stamps[key];
  const r = S.results[key];
  let html = "";
  if (stamp) html += `<div class="stamp fresh" role="img" aria-label="Signed by you">SIGNED <span>${esc(stamp)}</span></div>`;
  if (r) html += `<div class="result ${r.ok ? "" : "bad"}" role="${r.ok ? "status" : "alert"}">${esc(r.text)}${r.output ? `<pre>${esc(r.output)}</pre>` : ""}</div>`;
  return html;
}

async function pull(key) {
  const lever = S.model.levers.find((l) => leverKey(l) === key);
  if (!lever) return;
  const generation = lever.confirm?.kind === "phase_cost" ? S.costGrantGeneration : S.model.state.generation;
  S.busy[key] = true; delete S.results[key]; render();
  try {
    const { status, body } = await api("/api/pull", {
      method: "POST",
      body: JSON.stringify({ action: lever.action, generation, confirm: S.typed[key] || "", operation: leverOperation(lever),
        ...(lever.action === "decide" ? { answer: S.decision.answer, text: S.typed["decide-text"] || "" } : {}) }),
    });
    const ok = status < 300;
    const text = body.detached ? `Started ${body.command} as pid ${body.pid}. It keeps running if you close the console.`
      : ok ? `${body.command} finished.` : `${body.command} exited ${body.returncode}.`;
    S.results[key] = { ok, text, output: body.output };
    if (ok && (lever.confirm || lever.action === "decide")) {
      S.stamps[key] = `${lever.label.toLowerCase()} · ${new Date().toLocaleTimeString()}`;
      // The lever disappears once the kernel accepts it, so the receipt lives outside the lever.
      S.signed = { label: lever.label, summary: lever.summary, at: new Date().toLocaleTimeString(), command: body.command };
    }
    if (ok) { S.open[key] = false; S.typed[key] = ""; if (lever.action === "decide") { S.decision = { answer: "" }; S.typed["decide-text"] = ""; } }
    announce(text);
  } catch (error) {
    S.results[key] = { ok: false, text: error.message };
    announce(error.message);
  } finally {
    S.busy[key] = false;
    await refresh(true);
  }
}

// ---------- views ----------
function receipt() {
  const r = S.signed;
  if (!r) return "";
  return `<section class="receipt" role="status" aria-label="What you last signed">
    <div class="stamp fresh" role="img" aria-label="Signed by you">SIGNED <span>${esc(r.at)}</span></div>
    <div><b>${esc(r.label)}</b> <span class="muted">${esc(r.summary)}</span><br><code>${esc(r.command)}</code> ran, and buildctl wrote it to the history log.</div>
    <button class="btn quiet" data-dismiss-receipt>Dismiss</button></section>`;
}

function stopBlock(m, compact) {
  const e = m.escalation;
  const a = buildAspect(m);
  const cls = a.aspect === "caution" ? "caution" : a.aspect === "unknown" ? "unknown" : "";
  const n = m.state.current_phase;
  const p = n != null ? phaseByNumber(n) : null;
  return `<section class="stop ${cls}" aria-labelledby="stop-code">
    ${sig(a.aspect, a.word, "lg")}
    <div>
      <h2 class="stop-meaning" id="stop-code">${esc(e.meaning)}</h2>
      <p class="stop-remedy"><b>What to do:</b> ${esc(e.remedy)}${["STALE_RUN", "STALE_RUN_UNKNOWN_OPERATION"].includes(e.code) ? " " + esc(HEARTBEAT_WORDS.status_hint) : ""}</p>
      ${!compact && e.detail && e.code !== "CHECKPOINT_REQUIRED" ? `<p class="stop-detail"><span class="muted">Detail</span> ${esc(e.detail)}</p>` : ""}
      ${!compact && e.code === "PHASE_COST_LIMIT" ? `<p>${costLine(p?.cost_summary)}</p>${spendingLine(p)}` : ""}
      <p class="stop-code-line"><span class="muted">Code</span> <code class="stop-code">${esc(e.code)}</code> · <a href="/docs/#${encodeURIComponent(e.code)}" target="_blank" rel="noopener">what it means</a></p>
      ${compact ? `<p class="stop-remedy"><a href="#/stop">Open the stop: what happened and what you can do</a></p>` : ""}
    </div>
    ${p ? `<div class="stop-where">Phase <b>${p.number}</b>${esc(p.name)}<br><span class="muted">attempt ${p.attempts} · ${esc(stepWords(m.state.phase_step))}</span></div>` : "<div></div>"}
  </section>`;
}

function opCard(m) {
  const op = currentOperation(m);
  const n = m.state.current_phase;
  const track = stepTrack(m, phaseByNumber(m.heartbeat?.phase ?? n), { vertical: true });
  if (n == null || !op) {
    const last = m.state.completed_phases.at(-1);
    return track || `<div class="panel"><div class="empty"><p>No phase is in progress.</p>
      <p>${last != null ? `Phase ${last} was the last to clear.` : "Nothing has run yet."} Start runs the next phase.</p></div></div>`;
  }
  const stopped = heartbeatStatus(m.heartbeat) === "stopped_responding";
  const running = op.status === "started" && m.lock.held && !stopped;
  const status = stopped && op.status === "started" ? "unknown" : op.status;
  const statusWords = OP_STATUS_WORDS[status] || status;
  const aspect = status === "unknown" ? "unknown" : status === "failed" ? "danger" : running ? "occupied" : status === "completed" ? "clear" : "danger";
  const limit = m.config.limits?.max_phase_minutes || 0;
  const deadline = m.current?.deadline_at;
  const timeLimit = deadline && limit && running ? `<p class="muted panel-pad">Phase time limit · ${limit}m</p>` : "";
  const duration = op.started_at && (op.completed_at || !stopped)
    ? ` · <span data-since="${esc(op.started_at)}"${op.completed_at ? ` data-until="${esc(op.completed_at)}"` : ""}>${esc(span(op.started_at, op.completed_at))}</span>`
    : "";
  const documenter = op.id.includes(":document-") && m.documentation?.documenter;
  return `<div class="panel op">
    <div class="op-head">${sig(aspect, statusWords)}<h3>${running ? "Running now" : status === "unknown" ? "May or may not have finished" : "Last agent call"}: ${esc(op.label || opWords(op.kind))}</h3></div>
    ${track}
    <dl>${documenter ? `<dt>Role</dt><dd>docs writer · ${esc([documenter.model_family, documenter.prompt_lineage].filter(Boolean).join(" · "))}</dd>` : ""}
      <dt>Call</dt><dd><code>${esc(op.id)}</code></dd>
      <dt>Status</dt><dd>${esc(statusWords)}${op.detail_code ? ` · <code>${esc(op.detail_code)}</code>` : ""}</dd>
      <dt>Started</dt><dd>${op.started_at ? esc(clock(op.started_at)) + duration : "not started"}</dd>
      ${op.output_digest ? `<dt>Output</dt><dd><code>${esc(short(op.output_digest, 16))}</code></dd>` : ""}
    </dl>${activityStrip(m, op)}${timeLimit || (deadline && !running && !stopped ? `<p class="muted">Nothing is running. A retry starts a new try with a fresh ${limit}-minute time limit.</p>` : "")}</div>`;
}

function flatCost(group) {
  if (!group) return "unavailable";
  if (!group.calls) return money(0);
  return group.flat_usd == null ? "not reported" : money(group.flat_usd);
}

function reportedCost(group) {
  if (!group) return "unavailable";
  if (group.reported_usd == null) return "not reported";
  return money(group.reported_usd) + (group.missing_reported_dollars ? " (partial)" : "");
}

function costLine(group) {
  return `Flat ${flatCost(group)} · Reported ${reportedCost(group)}`;
}

function costTotals(report) {
  if (!report) return `<p class="note">${sig("caution", "Caution")} Cost totals unavailable</p>`;
  return `<p class="costs-total">${costLine(report.total)}</p>
    ${report.today ? `<p class="muted">Today (UTC) · ${costLine(report.today)}</p>` : ""}
    ${report.notices.map((notice) => `<p class="note">${sig("caution", "Caution")} ${esc(notice)}</p>`).join("")}`;
}

function costList(m) {
  const report = m.cost_report;
  const rows = Object.entries(report?.phases || {});
  const max = Math.max(0, ...rows.map(([, group]) => group.flat_usd || 0));
  const recent = rows.slice(-12);
  const live = m.state.status === "running" && m.lock.held && heartbeatStatus(m.heartbeat) !== "stopped_responding";
  return `<div class="panel panel-pad">${recent.length < rows.length ? `<p class="muted costs-head">Latest ${recent.length} of ${rows.length} phases with costs</p>` : ""}
    <ul class="costs" aria-label="Cost by phase">
    ${recent.map(([phase, group]) => `<li><span class="n">${phase}</span><span class="b ${live && Number(phase) === m.state.current_phase ? "now" : ""}" data-w="${max ? group.flat_usd / max : 0}"></span><span class="v">${costLine(group)}</span></li>`).join("")}
    </ul>${costTotals(report)}</div>`;
}

function jobsList(m) {
  if (!m.jobs.length) return "";
  return `<section class="section"><h2>Commands you ran here</h2><div class="panel"><ul class="jobs">
    ${m.jobs.slice().reverse().map((j) => `<li><code>${esc(j.command)}</code>
      <span class="st ${j.returncode ? "bad" : ""}">${j.detached ? `pid ${j.pid} · ` : ""}${j.returncode == null ? "running" : `exit ${j.returncode}`}</span></li>`).join("")}
  </ul></div></section>`;
}

// ---------- what agents did ----------
const { kind_words: KIND_WORDS, source_words: SOURCE_WORDS, flag_words: FLAG_WORDS } = ACTIVITY_WORDS;

function activityPhase(m) {
  if (S.route.view === "phases" && S.route.arg != null && S.route.arg !== "") return Number(S.route.arg);
  return m.state.current_phase;
}

function currentRecord(m, op) {
  if (!S.activity || !op || S.activity.phase !== op.phase) return null;
  return S.activity.operations.filter((o) => o.operation === op.id).at(-1) || null;
}

function usageText(usage) {
  if (!usage) return "";
  const tokens = (usage.input_tokens || 0) + (usage.output_tokens || 0);
  const parts = [];
  if (tokens) parts.push(`${tokens.toLocaleString()} tokens`);
  if (usage.reported_cost_usd != null) parts.push(money(usage.reported_cost_usd));
  return parts.join(" · ");
}

function activityStrip(m, op) {
  if (!m.evidence?.recording) return `<p class="muted">Recording is off, so there's no activity feed for this build.</p>`;
  const record = currentRecord(m, op);
  if (!record) return "";
  const open = record.state === "open";
  // This timestamp is specific to the agent record. The step track also sees gate output.
  const quiet = open && record.last_output_at ? `<dt>Last output</dt><dd><span data-since="${esc(record.last_output_at)}"></span> ago</dd>` : "";
  const usage = usageText(record.reported_usage);
  return `<dl class="strip">${quiet}
    <dt>Agent</dt><dd>${esc(record.agent_label || record.role)} (${esc(record.cli)})</dd>
    <dt>Reported</dt><dd>${record.files_reported} ${record.files_reported === 1 ? "file" : "files"} changed · ${record.commands_reported} ${record.commands_reported === 1 ? "command" : "commands"} <span class="tag">${esc(SOURCE_WORDS.agent_reported)}</span></dd>
    ${usage ? `<dt>Usage</dt><dd>${esc(usage)} <span class="tag">${esc(SOURCE_WORDS.agent_reported)}</span></dd>` : ""}
    </dl>`;
}

function flagsList(flags) {
  if (!flags?.length) return "";
  return `<ul class="flags">${flags.map((f) => `<li>${sig("caution", "flag")}<span>${esc(FLAG_WORDS[f.flag] || f.flag)}${f.path || f.tool || f.operation ? `: <code>${esc(f.path || f.tool || f.operation)}</code>` : ""}</span></li>`).join("")}</ul>`;
}

function flagsNote(m) {
  const flags = m.current?.evidence_flags;
  return flags?.length ? `<div class="panel-pad"><p><b>The agent's account and the change disagree</b></p>${flagsList(flags)}</div>` : "";
}

function receiptsNote(m) {
  const e = m.evidence;
  if (!e?.count) return "";
  return `<p class="muted panel-pad source">${e.count} sealed ${e.count === 1 ? "record" : "records"} on the evidence branch${e.pushed ? ", pushed." : ", not pushed."}</p>`;
}

function activityPanel(m, number, flags) {
  if (!m.evidence?.recording) return `<p class="empty">${esc(ACTIVITY_WORDS.off).replace("evidence.recording", "<code>evidence.recording</code>").replace("build.yaml", "<code>build.yaml</code>")}</p>`;
  const rows = S.activity?.phase === number ? S.activity.rows : [];
  const head = `<span hidden data-activity-phase="${number}"></span>${receiptsNote(m)}${flags?.length ? `<div class="panel-pad">${flagsList(flags)}</div>` : ""}`;
  if (!rows.length) return `${head}<p class="empty">${esc(ACTIVITY_WORDS.empty)}</p>`;
  const selected = S.recordRow;
  return `${head}${S.activity.truncated ? `<p class="muted panel-pad source">${esc(ACTIVITY_WORDS.truncated)}</p>` : ""}${selected ? `<pre class="file record-row" aria-label="${esc(ACTIVITY_WORDS.record)}">${esc(selected.text)}</pre>` : `<p class="muted panel-pad source">Choose a row to read the full record for it.</p>`}<div class="table-wrap flush feed-wrap"><table class="feed"><thead><tr>${ACTIVITY_WORDS.columns.map((label, i) => `<th${i === 4 ? " class=\"num\"" : ""}>${esc(label)}</th>`).join("")}</tr></thead><tbody>
    ${rows.slice().reverse().map((r) => `<tr class="row-link${S.newActivityRows.has(activityRowKey(r)) ? " activity-arrived" : ""}" tabindex="0" data-record="${esc(r.record)}" data-seq="${r.seq}" aria-selected="${selected?.record === r.record && selected?.seq === r.seq}">
      <td class="mono">${esc(clock(r.at))}</td><td>${esc(r.agent_label || r.role)}</td><td>${esc(KIND_WORDS[r.kind] || r.kind)}</td><td class="mono what">${esc(r.target)}</td>
      <td class="num mono">${r.exit_code ?? ""}</td><td><span class="tag ${r.source === "observed" ? "observed" : ""}">${esc(SOURCE_WORDS[r.source] || r.source)}</span></td></tr>`).join("")}
  </tbody></table></div>`;
}

// ---------- the step track: one phase attempt, drawn like the phase line ----------
const DOC_MODE_WORDS = { required: "docs required", optional: "docs optional", off: "docs off for this phase" };
function heartbeatNow() {
  const clock = S.serverClock;
  return clock ? clock.at + performance.now() - clock.received : Date.now();
}

function heartbeatStatus(heartbeat, now = heartbeatNow()) {
  const status = heartbeat?.status || "absent";
  if (["working", "quiet"].includes(status) && now - Date.parse(heartbeat.at) >= 15000) {
    return "stopped_responding";
  }
  return status;
}

function heartbeatMessage(heartbeat, now = heartbeatNow()) {
  switch (heartbeatStatus(heartbeat, now)) {
    case "working": return HEARTBEAT_WORDS.working;
    case "quiet": return HEARTBEAT_WORDS.quiet.replace("{minutes}", Math.floor((now - Date.parse(heartbeat.last_activity_at)) / 60000));
    case "stopped_responding": return heartbeat.at
      ? HEARTBEAT_WORDS.stopped_at.replace("{time}", clock(heartbeat.at, false))
      : HEARTBEAT_WORDS.stopped_responding;
    default: return "";
  }
}

function progressClock(start, end) {
  if (!start) return "";
  return `<time data-progress-start="${esc(start)}"${end ? ` data-until="${esc(end)}"` : ""}></time>`;
}

function stepTrack(m, p, { vertical = false } = {}) {
  const t = p?.track;
  if (!t || !t.steps?.length) return "";
  const h = m.heartbeat?.phase === p.number ? m.heartbeat : null;
  const status = heartbeatStatus(h);
  const live = status === "working" || status === "quiet";
  const stopped = status === "stopped_responding";
  const index = h ? t.steps.findIndex((st) => st.name === h.track_step && !st.skipped) : -1;
  const current = index >= 0 ? index : h ? t.steps.findIndex((st) => st.aspect === "occupied") : -1;
  const position = m.phases.findIndex((phase) => phase.number === p.number) + 1;
  const count = h ? `Phase ${position} of ${m.phases.length}${current >= 0 ? ` · step ${current + 1} of ${t.steps.length} (${t.steps[current].name})` : ""}` : `Phase ${p.number}`;
  const head = [`attempt ${t.attempt || 1}`, DOC_MODE_WORDS[t.documentation]].filter(Boolean).join(" · ");
  const ended = stopped ? h.at : null;
  // The supervisor sets the deadline when it starts the phase attempt.
  const limit = m.config.limits?.max_phase_minutes;
  const deadline = m.current?.number === p.number ? Date.parse(m.current.deadline_at) : NaN;
  const phaseStart = h && limit && Number.isFinite(deadline) ? new Date(deadline - limit * 60000).toISOString() : null;
  return `<div class="steps${vertical ? " v" : ""}">
    <p class="steps-head"><b>${esc(count)}</b><span>${esc(head)}</span>${phaseStart ? `<span>Phase elapsed ${progressClock(phaseStart, ended)}</span>` : ""}</p>
    ${stopped ? `<p class="steps-status">${esc(heartbeatMessage(h))}. ${esc(HEARTBEAT_WORDS.status_hint)}</p>` : ""}
    <ol aria-label="Steps of phase ${p.number}">${t.steps.map((st, i) => {
      const active = current === i;
      let aspect = st.aspect;
      if (active && live) aspect = "occupied";
      else if ((active && stopped) || (h && aspect === "occupied")) aspect = "unknown";
      const pulse = active && live ? ` step-pulse${status === "quiet" ? " step-quiet" : ""}` : "";
      return `<li class="${aspect === "clear" ? "done" : ""}${st.skipped ? " skipped" : ""}${pulse}"${active ? ' aria-current="step"' : ""}>
        ${sig(aspect, st.skipped ? "off" : ASPECT_WORDS[aspect])}<span class="name">${esc(st.name)}</span>
        <span class="meta${aspect === "danger" ? " blocked" : ""}">${esc(st.meta || "")}${active ? `
          ${h.step_started_at ? `<span class="step-clock">Step elapsed ${progressClock(h.step_started_at, ended)}</span>` : ""}
          ${live ? `<span class="${status === "quiet" ? "step-clock" : "motion-label"}" data-heartbeat-message>${esc(heartbeatMessage(h))}</span>` : ""}` : ""}</span></li>`;
    }).join("")}</ol></div>`;
}

const KIND_LABELS = PHASE_DETAIL_WORDS.doc_change_kinds;
function diffBlock(path, d) {
  if (!d) return "";
  if (!d.available) return `<p class="muted diff-note">${esc(d.reason)}</p>`;
  return `<div class="diff" role="group" aria-label="Change to ${esc(path)}">${d.lines.map((line) => {
    const mark = line[0], cls = line.startsWith("@@") ? "hunk" : mark === "+" ? "add" : mark === "-" ? "del" : "";
    if (cls === "hunk") {
      const at = /\+(\d+)(?:,(\d+))?/.exec(line), from = at ? Number(at[1]) : null, count = at ? Number(at[2] ?? 1) : 0;
      const where = from == null ? "" : count > 1 ? `lines ${from} to ${from + count - 1}` : `line ${from}`;
      return `<div class="hunk"><i aria-hidden="true">@@</i><span>${esc([where, line.replace(/^@@[^@]*@@ ?/, "")].filter(Boolean).join(" · "))}</span></div>`;
    }
    return `<div class="${cls}"><i aria-hidden="true">${mark === "-" ? "−" : mark === "+" ? "+" : " "}</i><span>${cls === "add" ? '<span class="announce">added: </span>' : cls === "del" ? '<span class="announce">removed: </span>' : ""}${esc(line.slice(1))}</span></div>`;
  }).join("")}${d.truncated ? `<div class="hunk"><i>⋯</i><span>${d.truncated} more lines</span></div>` : ""}</div>`;
}

function changeRow(number, path, d, { aspect = "clear", kind = "", reflects = "" } = {}) {
  const key = `${number}:${path}`;
  const lines = d?.available ? `+${d.added}${d.removed ? ` −${d.removed}` : ""}` : "";
  return `<details class="change" data-doc-open="${esc(key)}" ${S.docOpen[key] ? "open" : ""}>
    <summary>${sig(aspect, aspect === "danger" ? "outside the docs folders" : "inside the docs folders")}<span class="path">${esc(path)}</span>
      <span class="kind">${esc(kind)}</span><span class="reflects">${esc(reflects)}</span><span class="lines">${esc(lines)}</span></summary>
    ${diffBlock(path, d)}</details>`;
}

const GATE_NAMES = { links: "Links", changelog: "Changelog", forbidden_phrases: "Forbidden phrases" };
function docGates(gate, mode) {
  if (!gate) return `<p class="empty">The docs checks haven't run.</p>`;
  const failures = Object.fromEntries((gate.documentation?.failures || []).map((f) => [f.gate, f.problems || []]));
  const recorded = mode === "optional";
  const row = (name, ok, why) => `<div class="gate-row${ok ? "" : " failed"}">${sig(ok ? "clear" : "danger", ok ? "passed" : recorded ? "failed, recorded" : "failed")}<span>${esc(name)}</span><span class="why">${esc(why)}${!ok && recorded ? " · noted, didn't stop the phase" : ""}</span></div>`;
  const acceptance = gate.acceptance || {};
  const failedCommands = (acceptance.details || []).filter((d) => d.passed === false);
  return [
    row("Tests again", acceptance.passed !== false, acceptance.passed === false ? failedCommands.map((d) => d.output || JSON.stringify(d.target)).join(" · ") : "the phase's tests still pass with the new docs"),
    ...Object.entries(GATE_NAMES).map(([id, name]) => row(name, !failures[id], failures[id] ? failures[id].join(" · ") : { links: "every relative link and anchor resolves", changelog: "a user-visible change has a new entry, or none was needed", forbidden_phrases: "no documentation file gained a forbidden phrase" }[id])),
  ].join("");
}

function docsPanel(m, number) {
  const d = S.docs?.phase === number ? S.docs : null;
  if (!d) return `<p class="empty">Reading the docs record…</p>`;
  const sum = d.summary || {};
  const result = d.results.at(-1), gate = d.gates.at(-1);
  const passes = d.results.length;
  const label = (file) => (file || "").replace(/^DOC_(GATE_)?RESULT-|\.json$/g, "");
  const stale = Boolean(result && gate && label(result.file) !== label(gate.file));
  const facts = [["Mode", sum.mode], ["Docs writer", [sum.documenter?.vendor, sum.documenter?.model_family, sum.documenter?.prompt_lineage].filter(Boolean).join(" · ")],
    ["Reviewer", [sum.reviewer?.vendor, sum.reviewer?.model_family].filter(Boolean).join(" · ")],
    ["Passes", passes ? `${passes}${passes > 1 ? ` · ${passes - 1} send-back${passes > 2 ? "s" : ""}` : " · no send-backs"}` : "none yet"],
    ...(result ? [["User-visible", result.user_visible ? "yes" : "no"]] : [])];
  const out = d.out_of_scope.length ? `<h3 class="docs-sub">Outside the docs folders <small>documentation.paths: ${esc((sum.paths || []).join(", "))}</small></h3>
    ${d.out_of_scope.map((path) => changeRow(number, path, d.diffs[path], { aspect: "danger", kind: (result?.changes || []).some((c) => c.path === path) ? "reported" : "not reported", reflects: "outside the docs folders" })).join("")}` : "";
  const changes = result?.changes || [];
  const listed = changes.filter((c) => !d.out_of_scope.includes(c.path));
  return `<dl class="docs-facts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v || "")}</dd></div>`).join("")}</dl>
    ${out}
    ${result ? `<p class="docs-summary">${inline(result.summary || "")}<small>What the docs writer says it did (<span class="mono">${esc(result.file)}</span>). The changes below are what it actually did.${result.status === "no_change" ? ` It changed nothing: ${esc(result.reason)}` : ""}</small></p>` : `<p class="empty">${PHASE_DETAIL_WORDS.no_docs}</p>`}
    ${listed.length ? `<h3 class="docs-sub">${d.out_of_scope.length ? "Reported changes" : "Changes"} <small>${listed.length} file${listed.length > 1 ? "s" : ""} · choose one to read its change</small></h3>
      ${listed.map((c) => changeRow(number, c.path, d.diffs[c.path], { kind: KIND_LABELS[c.kind] || c.kind, reflects: c.reflects })).join("")}` : ""}
    <h3 class="docs-sub">Docs checks <small>${gate ? `<span class="mono">${esc(gate.file)}</span>` : ""}${sum.mode === "optional" ? " · optional: failures go to the reviewer and don't stop the phase" : ""}</small></h3>
    ${stale ? `<p class="note">These results are from pass ${d.gates.length}, which sent the docs writer back. Pass ${passes} stopped before its checks ran.</p>` : ""}
    ${docGates(gate, sum.mode)}`;
}

function releaseCheckLine(m) {
  const check = m.release_check;
  return check ? `<p class="note">${sig(check.aspect, check.aspect === "clear" ? "Passed" : "Caution")} ${esc(check.message)}</p>` : "";
}

function viewLine(m) {
  const done = m.state.completed_phases.length;
  const primary = m.levers.filter((l) => PRIMARY.includes(l.action));
  const shown = primary.filter((l) => l.enabled || ["start", "recover"].includes(l.action))
    .sort((a, b) => Number(b.enabled) - Number(a.enabled));
  return `<div class="view-head"><h1>Progress</h1><p>${done} of ${m.phases.length} phases clear${m.state.started_at ? ` · started ${esc(ago(m.state.started_at))}` : ""}</p></div>
    ${receipt()}${m.escalation ? stopBlock(m, true) : ""}
    <div class="section">${renderLine(m)}</div>
    <div class="cols section">
      <section><h2 class="h2">What you can do <small>Each action unlocks only when everything under it is true.</small></h2>${releaseCheckLine(m)}${renderLevers(shown)}</section>
      <aside><h2 class="h2">Current agent call</h2>${opCard(m)}
        <h2 class="h2 gap">Spend by phase</h2>${costList(m)}${jobsList(m)}</aside>
    </div>`;
}

function findingsPanel(m, phase = null) {
  const review = phase == null ? m.current?.review : phase.review;
  const register = phase == null ? m.findings.open : m.findings.open.filter((f) => f.phase === phase.number);
  const items = (review?.findings || []).filter((f) => !["resolved", "superseded"].includes(f.status));
  if (!items.length && !register.length) return `<p class="empty">${PHASE_DETAIL_WORDS.no_findings}</p>`;
  const list = items.length ? items : register;
  const order = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
  list.sort((a, b) => (order[a.severity] ?? 9) - (order[b.severity] ?? 9));
  return `${review ? `<p class="muted panel-pad source">The reviewer ${esc(VERDICT_WORDS[review.verdict] || review.verdict)}. ${register.length} finding${register.length === 1 ? "" : "s"} open ${phase == null ? "across all phases" : "in this phase"}. <span class="mono">${esc(review.file)}</span></p>` : ""}
    ${list.map((f) => `<article class="finding">
      <div><span class="sev sev-${esc(f.severity)}">${esc(f.severity)}</span></div>
      <div><h3>${esc(f.claim)}</h3>
        <p class="where">${esc(f.path)}${f.line ? `:${f.line}` : ""} · ${esc(f.kind)}${findingAuthor(f) ? ` · ${esc(findingAuthor(f))}` : ""}</p>
        <dl>${f.rationale ? `<dt>Why</dt><dd>${esc(f.rationale)}</dd>` : ""}${f.required_change ? `<dt>Change</dt><dd>${esc(f.required_change)}</dd>` : ""}
          <dt>Status</dt><dd>${esc(FINDING_STATUS_WORDS[f.status || "open"] || f.status)}${f.treatment ? ` · ${esc(TREATMENT_WORDS[f.treatment] || f.treatment)}` : ""}${(f.occurrences || 1) > 1 ? ` · raised ${f.occurrences} times` : ""}</dd></dl></div>
    </article>`).join("")}`;
}

function findingAuthor(finding) {
  return finding.specialists?.length ? finding.specialists.join(", ") : finding.specialist ||
    (finding.review_source === "combining" ? "Combining reviewer" : "");
}

function gatesPanel(m) {
  const gates = m.current?.gates || [];
  if (!gates.length) return `<p class="empty">No tests have run for this try.</p>`;
  return `<div class="table-wrap flush"><table><thead><tr><th>Run</th><th>Command</th><th class="num">Exit</th><th class="num">Seconds</th></tr></thead><tbody>
    ${gates.flatMap((g) => (Array.isArray(g.details) ? g.details : []).map((d) => `<tr>
      <td class="mono">${esc(g.file.replace("GATE_RESULT-", "").replace(".json", ""))}</td>
      <td class="mono">${esc(Array.isArray(d.command) ? d.command.join(" ") : JSON.stringify(d))}</td>
      <td class="num">${sig(d.exit_code === 0 ? "clear" : "danger", d.exit_code === 0 ? "passed" : "failed")} ${esc(d.exit_code ?? "")}</td>
      <td class="num mono">${esc(d.seconds ?? "")}</td></tr>`)).join("")}
  </tbody></table></div>`;
}

function artifactsPanel(m, files) {
  if (!files?.length) return `<p class="empty">${PHASE_DETAIL_WORDS.no_files}</p>`;
  return `<div class="split"><div class="table-wrap flush"><table><thead><tr><th>${PHASE_DETAIL_WORDS.file}</th><th class="num">${PHASE_DETAIL_WORDS.bytes}</th></tr></thead><tbody>
    ${files.map((f) => `<tr class="row-link" tabindex="0" data-artifact="${esc(f.path)}" aria-selected="${S.artifact?.path === f.path}"><td class="mono">${esc(f.name)}</td><td class="num mono">${f.bytes.toLocaleString()}</td></tr>`).join("")}
  </tbody></table></div><pre class="file" aria-label="File contents">${S.artifact ? esc(S.artifact.text) : "Choose a file to read it here."}</pre></div>`;
}

function approvalPanel(m) {
  const a = m.state.pending_approval;
  const p = phaseByNumber(a.phase);
  return `<div class="panel-pad"><p>You are approving <b>${esc(a.checkpoint)}</b> for phase ${a.phase}${p ? `, ${esc(p.name)}` : ""}. The approval covers exactly this:</p>
    <dl class="kv"><dt>Checkpoint</dt><dd>${esc(a.checkpoint)}</dd><dt>Phase attempt</dt><dd>${a.phase_attempt}</dd>
      <dt>Tree hash</dt><dd>${esc(a.tree_hash)}</dd><dt>Pinned commit</dt><dd>${esc(a.governance_sha)}</dd><dt>Repository HEAD</dt><dd>${esc(m.repo.head_sha)}</dd></dl>
    <p class="muted spaced">Read the phase prompt and the pinned files at that commit first. If the files change, buildctl refuses this approval.</p></div>`;
}

function spendingLine(phase) {
  if (!phase?.spending) return "";
  const { total, limit, left, granted } = phase.spending;
  return `<p>Phase budget used <span class="mono">${esc(total)}</span>${limit != null ? ` · Limit <span class="mono">${esc(limit)}</span> · Left <span class="mono">${esc(left)}</span>` : ""}${granted ? ` · Approved extra <span class="mono">${esc(granted)}</span>` : ""}</p>`;
}

function routingPanel(routing) {
  return `<p class="panel-pad">Review ${routing.review}</p><div class="table-wrap flush"><table><thead><tr><th>File</th><th>Assigned reviewers</th></tr></thead><tbody>
    ${Object.entries(routing.files).map(([path, names]) => `<tr><td class="mono">${esc(path)}</td><td>${esc(names.join(", "))}</td></tr>`).join("")}
    </tbody></table></div>`;
}

function operationsPanel(phase) {
  const ops = phase?.operations?.slice().sort((a, b) => String(a.started_at).localeCompare(String(b.started_at))) || [];
  const carried = phase?.review_routing?.carried || [];
  const notes = carried.map((item) => `<p class="panel-pad">${esc(item.reviewer)} carried from review ${item.from_review}.</p>`).join("");
  if (!ops.length) return `${notes}<p class="empty">${PHASE_DETAIL_WORDS.no_calls}</p>`;
  const showCost = ops.some((o) => o.cost);
  return `${notes}<div class="table-wrap flush"><table><thead><tr><th><span class="announce">Status</span></th><th>Call</th><th>Status</th><th>Started</th><th class="num">Took</th><th>Output</th>${showCost ? '<th class="num">Flat charge</th><th>Reported usage</th>' : ""}</tr></thead><tbody>
    ${ops.map((o) => {
      const aspect = { completed: "clear", started: "occupied", unknown: "unknown", failed: "danger" }[o.status] || "pending";
      return `<tr><td>${sig(aspect, OP_STATUS_WORDS[o.status] || o.status)}</td><td>${esc(o.label || opWords(o.kind))}</td><td>${esc(OP_STATUS_WORDS[o.status] || o.status)}${o.detail_code ? ` <code>${esc(o.detail_code)}</code>` : ""}</td>
        <td class="mono">${o.started_at ? esc(clock(o.started_at)) : ""}</td><td class="num mono">${o.started_at ? esc(span(o.started_at, o.completed_at)) : ""}</td>
        <td class="mono">${esc(short(o.output_digest, 12))}</td>${showCost ? `<td class="num mono">${esc(o.cost?.flat || "")}</td><td>${esc(o.cost?.reported || "")}</td>` : ""}</tr>`;
    }).join("")}</tbody></table></div>`;
}

function tabs(id, entries) {
  const active = S.tab[id] && entries.some((e) => e.id === S.tab[id]) ? S.tab[id] : entries[0].id;
  return `<div class="tabs" role="tablist" aria-label="Evidence">${entries.map((e) => `<button role="tab" id="tab-${id}-${e.id}" aria-controls="panel-${id}"
      aria-selected="${e.id === active}" tabindex="${e.id === active ? 0 : -1}" data-tab="${id}" data-tab-id="${e.id}">${esc(e.label)}${e.count != null ? `<span class="count">${e.count}</span>` : ""}</button>`).join("")}</div>
    <div class="tab-panel" role="tabpanel" id="panel-${id}" aria-labelledby="tab-${id}-${active}">${entries.find((e) => e.id === active).render()}</div>`;
}

function viewStop(m) {
  if (!m.escalation) {
    const a = buildAspect(m);
    if (heartbeatStatus(m.heartbeat) === "stopped_responding") {
      return `<div class="view-head"><h1>Stop</h1></div>${receipt()}<div class="panel"><div class="empty">
        <p>${sig(a.aspect, a.word)} ${esc(a.word)}.</p><p>${esc(HEARTBEAT_WORDS.status_hint)}</p></div></div>`;
    }
    return `<div class="view-head"><h1>Stop</h1></div>${receipt()}<div class="panel"><div class="empty">
      <p>${sig(a.aspect, a.word)} Nothing is stopped. The build is ${esc(a.word.toLowerCase())}.</p>
      <p>When buildctl stops, this page says why, shows what happened, and offers only the actions buildctl will accept.</p></div></div>`;
  }
  const n = m.state.current_phase;
  const p = n != null ? phaseByNumber(n) : null;
  const entries = [];
  if (m.state.pending_approval) entries.push({ id: "approval", label: "What you are approving", render: () => approvalPanel(m) + flagsNote(m) });
  const debate = m.current?.debate;
  if (debate?.awaiting_decision) entries.push({ id: "debate-turns", label: "Debate", count: debate.turns.length, render: () => debatePanel(debate) });
  const docCode = /^DOC(UMENTATION)?_/.test(m.escalation.code);
  if (p?.documentation && p.documentation !== "off" && docCode)
    entries.unshift({ id: "docs", label: PHASE_DETAIL_WORDS.docs, count: m.escalation.code === "DOC_SCOPE_VIOLATION" ? "outside the paths" : null, render: () => docsPanel(m, n) });
  entries.push({ id: "findings", label: PHASE_DETAIL_WORDS.findings, count: (m.current?.review?.findings || m.findings.open).filter((f) => !["resolved", "superseded", "operator_accepted"].includes(f.status)).length, render: () => findingsPanel(m) });
  if (debate && !debate.awaiting_decision) entries.push({ id: "debate-turns", label: "Debate", count: debate.turns.length, render: () => debatePanel(debate) });
  if (p?.documentation && p.documentation !== "off" && !docCode && p.doc_passes)
    entries.push({ id: "docs", label: PHASE_DETAIL_WORDS.docs, count: p.doc_passes, render: () => docsPanel(m, n) });
  entries.push({ id: "activity", label: ACTIVITY_WORDS.title, count: m.current?.evidence_flags?.length || null, render: () => activityPanel(m, n, m.current?.evidence_flags) });
  entries.push({ id: "operations", label: PHASE_DETAIL_WORDS.calls, count: p?.operations.length || 0, render: () => operationsPanel(p) });
  entries.push({ id: "gates", label: "Tests", render: () => gatesPanel(m) });
  entries.push({ id: "artifacts", label: PHASE_DETAIL_WORDS.files, count: m.current?.artifacts.length || 0, render: () => artifactsPanel(m, m.current?.artifacts) });
  if (m.current?.debate_request) entries.push({ id: "debate", label: "Debate request", render: () => `<p class="panel-pad">Run the debate, write the result to the path the request names, then retry.<br><code>${esc(m.current.debate_request)}</code></p>` });
  const levers = m.levers.filter((l) => STOP_LEVERS.includes(l.action));
  return `<div class="view-head"><h1>Stop</h1><p>${esc(ago(m.state.updated_at))}</p></div>
    ${stopBlock(m, false)}
    ${p && p.track?.steps.some((st) => st.aspect !== "pending" || st.skipped) ? `<div class="section">${stepTrack(m, p)}</div>` : ""}
    <div class="cols section">
      <section><h2 class="h2">What happened</h2>${tabs("stop", entries)}</section>
      <aside><h2 class="h2">What you can do <small>Only what buildctl will accept right now.</small></h2>${releaseCheckLine(m)}${renderLevers(levers, { emptyText: "Nothing to do here. Fix the cause outside buildctl, then come back." })}</aside>
    </div>`;
}

function viewPhases(m) {
  const selected = S.route.arg != null ? phaseByNumber(Number(S.route.arg)) : null;
  const docs = Boolean(m.documentation);
  const rows = m.phases.map((p) => `<tr class="row-link" tabindex="0" data-goto="#/phases/${p.number}" aria-selected="${selected === p}">
      <td class="num mono">${p.number}</td><td>${sig(p.aspect)}</td><td>${esc(p.name)}${p.checkpoint ? ` <span class="tag">checkpoint</span>` : ""}${p.milestones.map((s) => ` <span class="tag">${esc(s)}</span>`).join("")}</td>
      <td class="num mono" data-cell="att-${p.number}">${p.attempts || ""}</td><td class="num mono" data-cell="rev-${p.number}">${p.reviews || ""}</td>
      <td class="num mono" data-cell="rem-${p.number}">${p.remediations || ""}</td><td class="num mono" data-cell="deb-${p.number}">${p.debates || ""}</td>
      ${docs ? `<td class="num mono${p.documentation === "off" ? " muted" : ""}" data-cell="doc-${p.number}">${p.documentation === "off" ? "off" : p.doc_passes || ""}</td>` : ""}
      <td class="num mono" data-cell="cost-${p.number}">${flatCost(p.cost_summary)}</td><td class="num mono" data-cell="reported-${p.number}">${reportedCost(p.cost_summary)}</td><td class="mono">${esc(p.merge_policy)}</td></tr>`).join("");
  const table = `<div class="table-wrap"><table><thead><tr><th class="num">#</th><th><span class="announce">State</span></th><th>Phase</th><th class="num">Attempts</th><th class="num">Reviews</th><th class="num">Fixes</th><th class="num">Debates</th>${docs ? `<th class="num" title="Docs writer passes">Docs</th>` : ""}<th class="num">Flat</th><th class="num">Reported</th><th>Merge</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  let detail = "";
  if (selected) {
    const isCurrent = selected.number === m.state.current_phase;
    const limits = m.config.limits || {};
    detail = `<section class="section" aria-labelledby="phase-title"><div class="view-head"><h2 id="phase-title" class="stop-code">${sig(selected.aspect, ASPECT_WORDS[selected.aspect], "lg")} ${selected.number} · ${esc(selected.name)}</h2>
        <p>${esc(ASPECT_WORDS[selected.aspect])} · ${costLine(selected.cost_summary)}</p></div>
      ${spendingLine(selected)}
      <dl class="kv panel panel-pad"><dt>Attempts</dt><dd>${selected.attempts} of ${limits.max_phase_attempts ?? "?"}</dd>
        <dt>Reviews</dt><dd>${selected.reviews} of ${limits.max_semantic_review_attempts ?? "?"}</dd>
        <dt>Fix rounds</dt><dd>${selected.remediations}</dd><dt>Debates</dt><dd>${selected.debates} of ${limits.max_debate_rounds ?? "?"}</dd>
        <dt>Merge</dt><dd>${esc(selected.merge_policy)}${selected.checkpoint ? " · needs approval before it starts" : ""}</dd></dl>
      ${m.heartbeat?.phase === selected.number || selected.track?.steps.some((st) => st.aspect !== "pending") ? `<div class="section">${stepTrack(m, selected)}</div>` : ""}
      <div class="section">${tabs("phase", [
        ...(selected.documentation && selected.documentation !== "off" && selected.doc_passes ? [{ id: "docs", label: PHASE_DETAIL_WORDS.docs, count: selected.doc_passes, render: () => docsPanel(m, selected.number) }] : []),
        { id: "activity", label: ACTIVITY_WORDS.title, render: () => activityPanel(m, selected.number, isCurrent ? m.current?.evidence_flags : null) },
        { id: "operations", label: PHASE_DETAIL_WORDS.calls, count: selected.operations.length, render: () => operationsPanel(selected) },
        ...(selected.review_routing ? [{ id: "routing", label: "Review routing", render: () => routingPanel(selected.review_routing) }] : []),
        ...(!isCurrent && selected.specialists?.length ? [{ id: "findings", label: PHASE_DETAIL_WORDS.findings, render: () => findingsPanel(m, selected) }] : []),
        ...(isCurrent ? [{ id: "findings", label: PHASE_DETAIL_WORDS.findings, render: () => findingsPanel(m) }, { id: "artifacts", label: PHASE_DETAIL_WORDS.files, count: m.current?.artifacts.length || 0, render: () => artifactsPanel(m, m.current?.artifacts) }] : []),
      ])}</div></section>`;
  }
  return `<div class="view-head"><h1>Phases</h1><p>${m.phases.length} in build.yaml (${esc(configSource(m.config.source))})</p></div>${costTotals(m.cost_report)}${detail}<div class="section">${table}</div>`;
}

// ---------- plan: the roadmap in the operator's words ----------
// Discovery text marks code with backticks; set it in mono (the Machine Text Rule), escape everything else.
const inline = (value) => esc(value).replace(/`([^`]+)`/g, "<code>$1</code>");
function planNeeds(m) {
  const plan = m.plan || {}, notes = plan.notes || { before: {}, after: {} }, items = [];
  const e = m.escalation, n = m.state.current_phase;
  if (e) {
    const a = buildAspect(m);
    const note = e.code === "CHECKPOINT_REQUIRED" && n != null ? notes.before?.[n] : null;
    items.push({ aspect: a.aspect === "caution" ? "caution" : a.aspect === "unknown" ? "unknown" : "danger",
      text: note ? `Checkpoint before phase ${n}: ${note}` : e.meaning,
      link: "#/stop", linkText: e.code === "CHECKPOINT_REQUIRED" ? "Open the stop to approve" : "Open the stop" });
  }
  if (m.bootstrapped && m.trust && m.trust.ok === false)
    items.push({ aspect: "caution", text: `The pinned commit needs pinning again: ${m.trust.error || "this buildctl and the pinned commit no longer match"}`, link: "#/setup", linkText: "Open setup" });
  // Drafts never hold up the build, so they come last; the rail flag can scroll out of view on a narrow screen.
  if (m.drafts_waiting)
    items.push({ aspect: "caution", text: `${m.drafts_waiting === 1 ? "1 release draft waits" : `${m.drafts_waiting} release drafts wait`} for you to approve or discard. The build doesn't wait on them.`, link: "#/drafts", linkText: "Open drafts" });
  return items;
}

function planSentence(m) {
  const st = m.state, total = m.phases.length, done = (st.completed_phases || []).length, n = st.current_phase;
  const a = buildAspect(m);
  if (!m.bootstrapped) return "Not set up yet.";
  if (a.aspect === "occupied") return `Running phase ${n}. ${done} of ${total} phases clear.`;
  if (a.word === "Waiting for you") {
    const approval = st.pending_approval;
    if (approval && approval.checkpoint === "mvp_completion") return `Waiting for your OK after phase ${approval.phase}, the MVP milestone. ${done} of ${total} phases clear.`;
    if (approval && approval.checkpoint.startsWith("merge-")) return `Waiting for your approval to merge phase ${approval.phase}. ${done} of ${total} phases clear.`;
    return n != null ? `Waiting for you before phase ${n}. ${done} of ${total} phases clear.` : `Waiting for you. ${done} of ${total} phases clear.`;
  }
  if (a.aspect === "danger") return `Stopped at phase ${n}. ${done} of ${total} phases clear.`;
  if (st.status === "complete") return `Complete. All ${total} phases clear.`;
  return `${done} of ${total} phases clear.`;
}

function checkpointRow(m, p, where) {
  const plan = m.plan || {}, notes = plan.notes || { before: {}, after: {} };
  const st = m.state, done = new Set(st.completed_phases || []);
  const note = (where === "before" ? notes.before : notes.after)?.[p.number];
  const waiting = where === "before" && st.current_phase === p.number && (st.pending_approval || m.escalation?.code === "CHECKPOINT_REQUIRED");
  const later = (st.current_phase ?? -1) > p.number || st.status === "complete";
  const passed = where === "before" ? (done.has(p.number) || (st.current_phase === p.number && !waiting)) : done.has(p.number) && later;
  const aspect = waiting ? "caution" : passed ? "clear" : "danger";
  const label = waiting ? "waiting for your approval" : passed ? "approved" : "ahead, needs approval";
  return `<li class="plan-row plan-gate${waiting ? " is-waiting" : ""}">
    <span class="plan-sig">${sig(aspect, `Checkpoint ${label}`)}</span><span class="plan-num"></span>
    <div class="plan-body"><p class="plan-gate-text"><b>Checkpoint ${where} phase ${p.number}</b> <span class="muted">${esc(label)}</span></p>
      ${note ? `<p class="plan-out">${esc(note)}</p>` : ""}
      ${waiting ? `<p class="plan-meta"><a href="#/stop">Open the stop to approve</a></p>` : ""}</div></li>`;
}

function viewPlan(m) {
  const plan = m.plan || { outcomes: {}, notes: { before: {}, after: {} }, decisions: [], risks: [], has_lines: false };
  const a = buildAspect(m), needs = planNeeds(m);
  const liveTrack = m.heartbeat?.phase != null ? stepTrack(m, phaseByNumber(m.heartbeat.phase)) : "";
  const finalAt = m.config?.checkpoints?.mvp_completion;
  const rows = [];
  // Like the Phase Line, the cleared run from phase 0 folds into one row once it gets long.
  const done = new Set(m.state.completed_phases || []);
  let cleared = 0;
  while (cleared < m.phases.length && done.has(m.phases[cleared].number)) cleared++;
  const fold = cleared > 3 && cleared < m.phases.length;
  if (fold) rows.push(`<li class="plan-row plan-fold"><span class="plan-sig">${sig("clear")}</span><span class="plan-num"></span>
      <div class="plan-body"><button class="plan-fold-btn" type="button" data-fold aria-expanded="${!!S.planOpen}">${S.planOpen ? "Hide" : "Show"} phases 0 to ${cleared - 1} <span class="muted">${cleared} clear</span></button></div></li>`);
  for (const p of m.phases) {
    if (fold && !S.planOpen && p.number < cleared && !(p.checkpoint && p.number === cleared)) continue;
    if (p.checkpoint) rows.push(checkpointRow(m, p, "before"));
    const outcome = plan.outcomes?.[p.number];
    const facts = [p.attempts > 1 ? `${p.attempts} attempts` : "", p.cost_summary?.calls ? costLine(p.cost_summary) : ""].filter(Boolean);
    rows.push(`<li class="plan-row">
      <span class="plan-sig">${sig(p.aspect)}</span><span class="plan-num mono">${pad(p.number)}</span>
      <div class="plan-body"><h3 class="plan-name">${esc(p.name)}${p.milestones.map((s) => ` <span class="tag">${esc(s)}</span>`).join("")}</h3>
        ${outcome ? `<p class="plan-out">${inline(outcome)}</p>` : ""}
        ${(p.specialists || []).map((pick) => `<p class="plan-out"><b>${esc(pick.name)}</b> · ${esc(pick.reason)}</p>`).join("")}
        <p class="plan-meta">${esc(ASPECT_WORDS[p.aspect] || p.aspect)}${facts.length ? ` · <span class="mono">${esc(facts.join(" · "))}</span>` : ""} · <a href="#/phases/${p.number}">Details</a></p></div></li>`);
    if (finalAt === p.number && (plan.notes?.after?.[p.number])) rows.push(checkpointRow(m, p, "after"));
  }
  const bySection = {};
  for (const d of plan.decisions || []) (bySection[d.section] ||= []).push(d);
  const risks = plan.risks || [];
  return `<div class="view-head"><h1>Plan</h1><p>${m.phases.length} phases${plan.sha ? ` · roadmap at <span class="mono">${esc(short(plan.sha, 7))}</span>` : ""}</p></div>
    <section class="plan-now panel" aria-labelledby="plan-say">
      ${sig(a.aspect, a.word, "lg")}
      <div><p class="plan-say" id="plan-say" role="status">${esc(planSentence(m))}</p>
        ${needs.length ? `<ul class="plan-needs">${needs.map((x) => `<li>${sig(x.aspect)}<span>${esc(x.text)} <a href="${x.link}">${esc(x.linkText)}</a></span></li>`).join("")}</ul>`
          : `<p class="muted">Nothing waits on you.</p>`}</div>
    </section>
    ${plan.specialists?.length ? `<section class="section" aria-labelledby="specialist-roster"><h2 class="h2" id="specialist-roster">Specialist roster</h2>
      <div class="plan-decisions panel">${plan.specialists.map((entry) => `<details data-brief="${esc(entry.name)}"${openBriefs.has(entry.name) ? " open" : ""}><summary>${esc(entry.name)} <span class="muted">${esc(entry.reason || "")}</span></summary>
        <pre class="file" aria-label="Specialist brief">${esc(entry.brief_text || "Brief unavailable.")}</pre></details>`).join("")}</div></section>` : ""}
    <div class="section">${renderLine(m)}</div>
    ${liveTrack ? `<div class="section">${liveTrack}</div>` : ""}
    <section class="section" aria-labelledby="plan-steps"><h2 class="h2" id="plan-steps">Phases <small>${plan.has_lines ? "In plain words, from docs/ROADMAP.md." : "docs/ROADMAP.md has no outcome lines yet; buildctl-discover writes them when a phase has an outcome."}</small></h2>
      <ol class="plan-list panel">${rows.join("")}</ol></section>
    <div class="cols section">
      <section aria-labelledby="plan-risks"><h2 class="h2" id="plan-risks">Accepted risks <small>${risks.length} recorded in docs/DISCOVERY_RISKS.md</small></h2>
        ${risks.length ? `<ul class="plan-risks panel">${risks.map((r) => `<li>${r.severity ? `<span class="sev sev-${esc(r.severity)}">${esc(r.severity)}</span>` : `<span class="sev sev-LOW">OPEN</span>`}
          <div><p><span class="mono muted">${esc(r.id)}</span> ${inline(r.text)}</p>${r.accepted_by ? `<p class="muted">Accepted by ${esc(r.accepted_by)}${r.reason ? `: ${inline(r.reason)}` : ""}</p>` : ""}</div></li>`).join("")}</ul>`
          : `<p class="empty panel">No accepted risks.</p>`}</section>
      <aside aria-labelledby="plan-decisions"><h2 class="h2" id="plan-decisions">Decisions <small>${(plan.decisions || []).length} in docs/DISCOVERY_DECISIONS.md</small></h2>
        ${Object.keys(bySection).length ? `<div class="plan-decisions panel">${Object.entries(bySection).map(([section, list]) => `<details><summary>${esc(section)} <span class="muted mono">${list.length}</span></summary>
          <ul>${list.map((d) => `<li><span class="mono muted">${esc(d.id)}</span> ${inline(d.text)}</li>`).join("")}</ul></details>`).join("")}</div>`
          : `<p class="empty panel">No discovery decisions recorded.</p>`}</aside>
    </div>`;
}

// ---------- draft: a discovery session, read-only, before anyone finalizes it ----------
// buildctl-ui --session NAME. The model comes from buildctl-discover status and check; the console
// shows it and names the next command. It never finalizes: that stays a terminal act.
function draftAspect(d) {
  const toFix = d.failures.length + d.findings.length;
  if (d.passes) return { aspect: "clear", word: "Ready to finalize", sub: "the check passes" };
  if (d.questions.length) return { aspect: "caution", word: "Waiting for you", sub: `${d.questions.length} call${d.questions.length === 1 ? "" : "s"} open` };
  if (toFix) return { aspect: "danger", word: "Check failing", sub: `${toFix} to fix` };
  return { aspect: "unknown", word: "Not checked", sub: "buildctl-discover check gave no verdict" };
}

function renderDraftBar(m) {
  const d = m.draft, a = draftAspect(d);
  const repoName = m.repo.path.split("/").filter(Boolean).pop();
  $("#bar-repo").innerHTML = `<strong>${esc(repoName)}</strong><span>draft · session ${esc(d.session)}</span>`;
  $("#bar-aspect").innerHTML = `${sig(a.aspect, a.word, "lg")}<span><b>${esc(a.word)}</b><br><span class="mono">${esc(a.sub || "")}</span></span>`;
  $("#bar-facts").innerHTML = `
    <div><dd><span class="demo-flag" title="A buildctl-discover proposal. Nothing here counts until it's finalized and pinned.">DRAFT</span></dd></div>
    <div><dt>Digest</dt><dd><code>${esc(short(d.digest, 12))}</code></dd></div>
    <div class="opt"><dt>Phases</dt><dd>${m.phases.length}</dd></div>
    <div class="opt"><dt>Calls open</dt><dd>${d.questions.length}</dd></div>`;
  $("#stop-flag").hidden = true;
  const root = m.control_root.split("/").filter(Boolean);
  $("#rail-foot").innerHTML = `<span title="${esc(m.control_root)}">Session in <code>…/${esc(root.slice(-2).join("/"))}</code></span><br>${d.events.length} recent events`;
  for (const link of document.querySelectorAll(".rail a")) {
    if (link.dataset.route === "plan") link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${a.word} · draft ${d.session} · buildctl`;
}

function draftNext(d) {
  const base = `buildctl-discover --session ${d.session}`;
  if (d.passes) return { say: "The check passes. Finalizing writes the roadmap into the repository. Pin the commit afterwards.", cmd: `${base} finalize --confirm ${short(d.digest, 12)}` };
  if (d.questions.length) return { say: "Answer the open calls through the interviewer, then check again.", cmd: `${base} check` };
  return { say: "The interviewer fixes what the check lists, or you accept a finding as a risk. Then check again.", cmd: `${base} check` };
}

function viewDraft(m) {
  const d = m.draft, a = draftAspect(d), next = draftNext(d);
  const plan = m.plan || { outcomes: {}, notes: { before: {}, after: {} }, decisions: [], risks: [] };
  const finalAt = m.config?.checkpoints?.mvp_completion;
  const gate = (p, where) => {
    const note = plan.notes?.[where]?.[p.number];
    return `<li class="plan-row plan-gate"><span class="plan-sig">${sig("pending", "Checkpoint")}</span><span class="plan-num"></span>
      <div class="plan-body"><p class="plan-gate-text"><b>Checkpoint ${where} phase ${p.number}</b></p>${note ? `<p class="plan-out">${inline(note)}</p>` : ""}</div></li>`;
  };
  const rows = [];
  for (const p of m.phases) {
    if (p.checkpoint) rows.push(gate(p, "before"));
    const outcome = plan.outcomes?.[p.number];
    rows.push(`<li class="plan-row"><span class="plan-sig">${sig("pending")}</span><span class="plan-num mono">${pad(p.number)}</span>
      <div class="plan-body"><h3 class="plan-name">${esc(p.name)}${p.milestones.map((s) => ` <span class="tag">${esc(s)}</span>`).join("")}</h3>
        ${outcome ? `<p class="plan-out">${inline(outcome)}</p>` : `<p class="plan-meta">No outcome line yet.</p>`}</div></li>`);
    if (finalAt === p.number) rows.push(gate(p, "after"));
  }
  const calls = d.questions.map((q) => `<li>${sig("caution")}<span><span class="mono muted">${esc(q.id)}</span> ${inline(q.text)}</span></li>`);
  const fixes = d.failures.map((f) => `<li>${sig("danger")}<span><span class="mono muted">${esc(f.rule)}</span> ${inline(f.text)}</span></li>`);
  const findings = d.findings;
  const bySection = {};
  for (const x of plan.decisions || []) (bySection[x.section] ||= []).push(x);
  const events = [...d.events].reverse();
  return `<div class="view-head"><h1>Draft plan</h1><p>Session <span class="mono">${esc(d.session)}</span> · ${m.phases.length} phases · digest <span class="mono">${esc(short(d.digest, 12))}</span></p></div>
    <section class="plan-now panel" aria-labelledby="draft-say">
      ${sig(a.aspect, a.word, "lg")}
      <div><p class="plan-say" id="draft-say" role="status">${esc(next.say)}</p>
        ${calls.length || fixes.length ? `<ul class="plan-needs">${calls.join("")}${fixes.join("")}</ul>` : ""}
        <pre class="file draft-cmd" aria-label="Next command">${esc(next.cmd)}</pre></div>
    </section>
    <section class="section" aria-labelledby="draft-steps"><h2 class="h2" id="draft-steps">Phases <small>From the proposal's docs/ROADMAP.md. Nothing has run.</small></h2>
      <ol class="plan-list panel">${rows.join("") || `<li class="plan-row"><p class="empty">No phases proposed yet.</p></li>`}</ol></section>
    <div class="cols section">
      <section aria-labelledby="draft-findings"><h2 class="h2" id="draft-findings">Open review findings <small>${findings.length} the check counts against the draft</small></h2>
        ${findings.length ? `<ul class="plan-risks panel">${findings.map((f) => `<li><span class="sev sev-${esc(f.severity)}">${esc(f.severity)}</span>
          <div><p><span class="mono muted">${esc(f.id)}</span> ${inline(f.text)}</p><p class="muted">On ${esc(f.target)}</p></div></li>`).join("")}</ul>`
          : `<p class="empty panel">No open findings.</p>`}
        <h2 class="h2 gap" id="draft-decisions">Decisions <small>${(plan.decisions || []).length} so far</small></h2>
        ${Object.keys(bySection).length ? `<div class="plan-decisions panel">${Object.entries(bySection).map(([section, list]) => `<details><summary>${esc(section)} <span class="muted mono">${list.length}</span></summary>
          <ul>${list.map((x) => `<li><span class="mono muted">${esc(x.id)}</span> ${inline(x.text)}</li>`).join("")}</ul></details>`).join("")}</div>`
          : `<p class="empty panel">No decisions recorded yet.</p>`}</section>
      <aside aria-labelledby="draft-feed"><h2 class="h2" id="draft-feed">What the interviewer recorded <small>newest first, refreshes on its own</small></h2>
        ${events.length ? `<div class="table-wrap flush feed-wrap panel"><table class="feed"><tbody>${events.map((e) => `<tr><td class="mono">${e.at ? esc(clock(e.at)) : ""}</td><td class="what">${inline(e.text)}</td></tr>`).join("")}</tbody></table></div>`
          : `<p class="empty panel">Nothing recorded yet.</p>`}</aside>
    </div>`;
}

// ---------- release drafts ----------
// buildctl-drafts' runs, read from its files. Approving is the operator's read, so it is signed with the
// draft's digest; discarding records only. Nothing here publishes.
const DRAFT_SIGN = 7;
function releaseAspect(d) {
  if (d.state === "approved") return ["clear", "approved"];
  if (d.verdict !== "sourced") return ["danger", "failed a check"];
  return ["caution", "waiting for you"];
}
function draftCount(d) { return d.claims.length ? `${d.backed}/${d.claims.length}` : "no claims"; }

function markdown(text) {
  // A small, escaped renderer for draft bodies: headings, paragraphs, lists, fenced code, inline code, bold.
  const span = (value) => esc(value).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  const out = []; let list = null, para = [], code = null;
  const flush = () => { if (para.length) { out.push(`<p>${span(para.join(" "))}</p>`); para = []; } if (list) { out.push(`</${list}>`); list = null; } };
  for (const line of String(text || "").split("\n")) {
    if (code !== null) { if (/^```/.test(line)) { out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`); code = null; } else code.push(line); continue; }
    if (/^```/.test(line)) { flush(); code = []; continue; }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) { flush(); const level = Math.min(4, h[1].length + 1); out.push(`<h${level}>${span(h[2])}</h${level}>`); continue; }
    const item = line.match(/^\s*(?:([-*])|(\d+)\.)\s+(.*)$/);
    if (item) { if (para.length) { out.push(`<p>${span(para.join(" "))}</p>`); para = []; } const kind = item[1] ? "ul" : "ol";
      if (list !== kind) { if (list) out.push(`</${list}>`); out.push(`<${kind}>`); list = kind; } out.push(`<li>${span(item[3])}</li>`); continue; }
    if (!line.trim()) { flush(); continue; }
    if (list) { out.push(`</${list}>`); list = null; }
    para.push(line.trim());
  }
  if (code !== null) out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
  flush();
  return out.join("");
}

function claimRow(c, open) {
  const where = [c.ref, c.line ? `:${c.line}` : ""].join("");
  const kind = { file: "file", commit: "commit", changelog: "changelog", finding: "open finding" }[c.kind] || c.kind || "source";
  const quote = c.quote ? `<div class="quote"><span class="muted">Quoted from ${esc(c.ref || "")}</span>${esc(c.quote)}</div>` : "";
  const why = c.why ? `<span class="why">${esc(c.why)}</span>` : "";
  return `<li class="${c.why ? "unbacked" : ""}"><details ${open ? "open" : ""}><summary>${sig(c.why ? "danger" : "clear", c.why ? "unbacked" : "backed")}<span class="n">${c.n}</span>
    <span>${inline(c.text)}</span><span class="src">${esc(kind)} · ${esc(kind === "commit" ? short(where, 7) : where)}</span>${why}</summary>${quote}</details></li>`;
}

function draftChecks(d) {
  const rows = [];
  rows.push(`<li>${sig(d.voice && !/plain/.test(d.voice) ? "clear" : "pending", "voice file")}<span>Voice</span><span class="detail">${esc(d.voice || "none, written plain")}</span></li>`);
  for (const item of d.contract) rows.push(`<li class="blocked">${sig("danger", "failed")}<span>Shape of the draft</span><span class="detail">${esc(item)}</span></li>`);
  if (d.lint.length) for (const item of d.lint) rows.push(`<li class="blocked">${sig("danger", "failed")}<span>Voice rules</span><span class="detail">${esc(item)}</span></li>`);
  else rows.push(`<li>${sig("clear", "yes")}<span>Voice rules</span><span class="detail">no banned phrases, within the word limit</span></li>`);
  return `<ul class="conds draft-checks">${rows.join("")}</ul>`;
}

function draftSign(d) {
  const key = `draft:${d.id}`;
  if (d.state === "approved") {
    return `<div class="draft-decision"><div class="stamp${S.stamps[key] ? " fresh" : ""}" role="img" aria-label="Signed by you">SIGNED <span>approved${d.decided_at ? ` · ${esc(day(d.decided_at))} ${esc(clock(d.decided_at))}` : ""}</span></div>
      <p class="muted">Recorded in the drafts log. Nothing was posted.</p>${renderResult(key, { stamp: false })}</div>`;
  }
  const busy = S.busy[key];
  if (!S.open[key]) {
    return `<div class="draft-decision"><button class="btn quiet" data-draft-open="${esc(d.id)}" aria-expanded="false">Review and sign…</button>
      <button class="btn quiet" data-draft-discard="${esc(d.id)}" ${busy ? "disabled" : ""}>Discard</button>
      <p class="muted">Either one only records your decision in the drafts log. Nothing is posted.</p>${renderResult(key)}</div>`;
  }
  const typed = S.typed[key] || "";
  const want = d.digest.slice(0, DRAFT_SIGN);
  const match = typed.trim().toLowerCase() === want;
  const unbacked = d.claims.filter((c) => c.why);
  const failing = unbacked.length || d.lint.length || d.contract.length
    ? `<p class="ceremony-warn">${sig("danger", "failed a check")} You are approving a draft that failed ${unbacked.length + d.lint.length + d.contract.length === 1 ? "a check" : "checks"}:</p>
       <ul class="ceremony-list">${unbacked.map((c) => `<li>Claim ${c.n}: ${inline(c.text)} <span class="muted">${esc(c.why)}</span></li>`).join("")}${[...d.lint, ...d.contract].map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : "";
  return `<div class="ceremony" role="group" aria-label="Sign ${esc(d.title)}">
    <p class="ceremony-caption"><b>What you are approving.</b> The checks proved each claim cites a source that exists. They didn't prove the source backs the claim, or that every sentence is in the claims list. That read is yours.</p>
    ${failing}
    <div><div class="muted">Digest of this draft</div><div class="evidence"><mark>${esc(want)}</mark>${esc(d.digest.slice(DRAFT_SIGN))}</div></div>
    <div class="ceremony-row">
      <div class="field"><label for="typed-${esc(key)}">Type the first ${DRAFT_SIGN} characters of the digest</label>
        <input id="typed-${esc(key)}" data-typed="${esc(key)}" data-want="${esc(want)}" value="${esc(typed)}" autocomplete="off" spellcheck="false"
          aria-invalid="${typed && !match ? "true" : "false"}" aria-describedby="hint-${esc(key)}">
        <span class="hint" id="hint-${esc(key)}">${typed && !match ? "Doesn't match the digest yet." : "If the draft changes before you sign, the console refuses."}</span></div>
      <button class="btn sign" data-draft-sign="${esc(d.id)}" ${match && !busy ? "" : "disabled"}>${busy ? "Signing…" : "Sign and approve"}</button>
      <button class="btn quiet" data-draft-cancel="${esc(d.id)}">Cancel</button>
    </div>${renderResult(key)}</div>`;
}

function draftPanel(d, run) {
  const unbacked = d.claims.filter((c) => c.why);
  const [aspect, word] = releaseAspect(d);
  const head = `<div class="ledger-head">${sig(d.verdict === "sourced" ? "clear" : "danger", d.verdict)}
      <h3>${d.backed} of ${d.claims.length} claims cite a source that exists</h3><small>checked by code, not a model</small></div>
    ${unbacked.length ? `<ol class="claims urgent">${unbacked.map((c) => claimRow(c, true)).join("")}</ol>` : ""}`;
  const backed = d.claims.filter((c) => !c.why);
  const fields = d.kind === "positioning" && (d.fields.description || (d.fields.topics || []).length)
    ? `<h4 class="ledger-sub">Repository</h4><dl class="ledger-fields"><dt>Description</dt><dd>${esc(d.fields.description || "")}</dd>
       <dt>Topics</dt><dd>${(d.fields.topics || []).map((t) => `<code>${esc(t)}</code>`).join(" ")}</dd></dl>` : "";
  const limits = d.known_limits.length ? `<h4 class="ledger-sub">Known limits <small>the writer's list, printed after the body</small></h4>
    <ul class="ledger-list">${d.known_limits.map((t) => `<li>${inline(t)}</li>`).join("")}</ul>` : "";
  const ledger = `<h4 class="ledger-sub">Claims</h4><ol class="claims">${backed.map((c) => claimRow(c, false)).join("")}</ol>
    ${fields}${limits}<h4 class="ledger-sub">Checks</h4>${draftChecks(d)}`;
  const words = (d.body.match(/[\w'-]+/g) || []).length;
  return `<div class="draft-grid">
    <div class="draft-head">${head}</div>
    <aside class="draft-ledger" aria-label="Claims">${ledger}</aside>
    <article class="draft-page" aria-label="${esc(d.title)}">
      <p class="draft-meta">${sig(aspect, word)} ${esc(word)} · ${esc(d.kind)} · ${d.attempts || 1} ${d.attempts > 1 ? "attempts" : "attempt"} · ${words} words · ${money(d.cost)}</p>
      <div class="prose"><h3 class="prose-title">${esc(d.heading || d.title)}</h3>${markdown(d.body.replace(/^#\s[^\n]*\n/, ""))}</div>
      ${draftSign(d)}
    </article></div>`;
}

function draftLever(lever) {
  const key = "drafts-make";
  const locked = !lever.enabled;
  const blocked = lever.conditions.filter((c) => !c.held);
  const conds = `<ul class="conds">${lever.conditions.map((c) => `<li class="${c.held ? "" : "blocked"}">${sig(c.held ? "clear" : "danger", c.held ? "yes" : "no")}<span>${esc(c.label)}</span><span class="detail">${esc(c.detail || "")}</span></li>`).join("")}</ul>`;
  const note = locked ? `<p class="lock-note" id="lock-${key}">${ico("lock")}Not available until ${blocked.length === 1 ? "this is true" : "these are true"}: ${esc(blocked.map((c) => c.label.charAt(0).toLowerCase() + c.label.slice(1)).join("; "))}.</p>` : "";
  const kinds = lever.kinds.map((k) => ({ "release-notes": "release notes", positioning: "positioning", "launch-post": "launch post", "demo-script": "demo script", social: "social post" }[k]));
  const milestone = S.draftMilestone && lever.milestones.includes(S.draftMilestone) ? S.draftMilestone : lever.milestones[lever.milestones.length - 1];
  let ceremony = "";
  if (S.open[key] && !locked) {
    const typed = S.typed[key] || "";
    const match = typed.trim().toLowerCase() === (milestone || "").toLowerCase();
    const pick = lever.milestones.length > 1 ? `<div class="field"><label for="draft-milestone">Milestone</label><select id="draft-milestone" data-draft-milestone>
      ${lever.milestones.map((name) => `<option ${name === milestone ? "selected" : ""}>${esc(name)}</option>`).join("")}</select></div>` : "";
    ceremony = `<div class="ceremony" role="group" aria-label="Start a paid drafts run">
      <p class="ceremony-caption"><b>What you are paying for.</b> ${kinds.length} writer calls at about ${money(lever.estimate / kinds.length / 2)} each, booked against today's cap. Each draft may be rewritten once, so the run books at most ${money(lever.estimate)}.</p>
      ${pick}<div><div class="muted">Milestone</div><div class="evidence"><mark>${esc(milestone)}</mark></div></div>
      <div class="ceremony-row"><div class="field"><label for="typed-${key}">Type the milestone's name</label>
        <input id="typed-${key}" data-typed="${key}" data-want="${esc(milestone)}" value="${esc(typed)}" autocomplete="off" spellcheck="false" aria-invalid="${typed && !match ? "true" : "false"}" aria-describedby="hint-${key}">
        <span class="hint" id="hint-${key}">The run keeps going if you close the console.</span></div>
      <button class="btn sign" data-draft-make ${match && !S.busy[key] ? "" : "disabled"}>${S.busy[key] ? "Starting…" : "Sign and write"}</button>
      <button class="btn quiet" data-draft-cancel="make">Cancel</button></div></div>`;
  }
  return `<div class="interlock"><article class="lever ${locked ? "locked" : ""}" id="lever-${key}">
    <div class="lever-plate">${locked ? ico("lock") : ""}</div>
    <div class="lever-body"><div class="lever-head"><div><h3>Write drafts <span class="tag">paid</span> <span class="tag">keeps running in the background</span></h3>
      <p>${esc(kinds.join(", "))}, from one completed milestone. Up to ${money(lever.estimate)}: ${kinds.length} drafts at ${money(lever.estimate / kinds.length / 2)}, each may be rewritten once.</p></div>
      <button class="btn quiet" data-draft-open="make" ${locked ? `disabled aria-describedby="lock-${key}"` : ""} aria-expanded="${S.open[key] ? "true" : "false"}">Write drafts…</button></div>
      ${conds}${note}${ceremony}${renderResult(key)}</div></article></div>`;
}

function viewDrafts(m) {
  const v = S.drafts;
  if (!v) return `<div class="view-head"><h1>Release drafts</h1></div><p class="loading">Reading the drafts…</p>`;
  const lever = `<section class="section"><h2 class="h2">Write new drafts <small>A fresh run from a milestone. Earlier drafts stay.</small></h2>${draftLever(v.lever)}</section>`;
  if (!v.runs.length) {
    return `<div class="view-head"><h1>Release drafts</h1><p>Nothing here is published</p></div>
      <div class="panel"><div class="empty"><p>No drafts yet.</p><p class="muted">buildctl-drafts writes release notes, positioning, a launch post and a demo script from a finished milestone, and checks that every claim cites a source that exists.</p></div></div>${lever}`;
  }
  const run = v.runs.find((r) => r.id === S.draftRun) || v.runs[0];
  const shown = run.drafts.filter((d) => d.state !== "discarded");
  const discarded = run.drafts.filter((d) => d.state === "discarded");
  const selected = run.drafts.find((d) => d.id === S.tab.drafts) || shown[0] || run.drafts[0];
  const social = !run.drafts.some((d) => d.kind === "social");
  const tab = (d) => { const [aspect, word] = releaseAspect(d); const on = d.id === selected.id;
    return `<button role="tab" id="tab-drafts-${esc(d.id)}" aria-selected="${on}" tabindex="${on ? 0 : -1}" aria-controls="panel-drafts" data-tab="drafts" data-tab-id="${esc(d.id)}">${sig(aspect, word)}${esc(d.title)}<span class="count">${esc(draftCount(d))}</span></button>`; };
  const skipped = social ? `<span class="tab-skipped" title="${v.operator_voice ? "Not part of this run." : "Write ~/.config/buildctl/voice.md to get a social post."}">${sig("pending", "skipped")}Social post<span class="count">${v.operator_voice ? "not in this run" : "no voice file"}</span></span>` : "";
  const runs = v.runs.length > 1 ? `<label class="drafts-run">Run <select data-draft-run>${v.runs.map((r) => `<option value="${esc(r.id)}" ${r.id === run.id ? "selected" : ""}>${esc(day(r.at))} ${esc(clock(r.at))} · ${esc(r.label)} · ${r.drafts.length} drafts · ${money(r.cost)}</option>`).join("")}</select></label>`
    : `<p class="drafts-run mono">${esc(day(run.at))} ${esc(clock(run.at))} · ${run.drafts.length} drafts · ${money(run.cost)}</p>`;
  const gone = discarded.length ? `<p class="drafts-discarded">${discarded.length} discarded: ${discarded.map((d) => `<button class="linkish" data-tab="drafts" data-tab-id="${esc(d.id)}">${esc(d.title)}</button>`).join(", ")}</p>` : "";
  const banner = selected.state === "discarded" ? `<p class="draft-gone">You discarded this draft${selected.decided_at ? ` ${esc(ago(selected.decided_at))}` : ""}. It stays in the run. Approving it would still need your signature.</p>` : "";
  return `<div class="view-head"><h1>Release drafts</h1><p>Milestone ${esc(run.label)} · written from <span class="mono">${esc(short(run.until, 7))}</span> · nothing here is published</p>${runs}</div>
    <div class="tabs drafts-tabs" role="tablist" aria-label="Drafts in this run">${shown.map(tab).join("")}${skipped}</div>${gone}
    <div class="tab-panel" role="tabpanel" id="panel-drafts">${banner}${draftPanel(selected, run)}</div>${lever}`;
}

async function loadDrafts() {
  if (S.route.view !== "drafts") { const had = S.drafts != null; S.drafts = null; S.draftsKey = ""; return had; }
  try {
    const { body } = await api("/api/drafts");
    const key = JSON.stringify(body);
    if (key === S.draftsKey) return false;
    S.drafts = body; S.draftsKey = key;
    return true;
  } catch (error) { S.drafts = { runs: [], lever: { enabled: false, conditions: [{ label: "Drafts readable", held: false, detail: error.message }], kinds: [], milestones: [], estimate: 0 }, operator_voice: false }; return true; }
}

async function draftPull(key, payload, { stampOnOk = false } = {}) {
  S.busy[key] = true; delete S.results[key]; render();
  try {
    const { status, body } = await api("/api/drafts", { method: "POST", body: JSON.stringify(payload) });
    const ok = status < 300;
    const text = body.detached ? `Started ${body.command} as pid ${body.pid}. It keeps running if you close the console; new drafts appear here when it finishes.`
      : ok ? `${body.command} finished.` : `${body.command} exited ${body.returncode}.`;
    S.results[key] = { ok, text, output: body.detached ? "" : body.output };
    if (ok) { S.open[key] = false; S.typed[key] = ""; if (stampOnOk) S.stamps[key] = "approved"; }
    announce(text);
  } catch (error) {
    S.results[key] = { ok: false, text: error.message }; announce(error.message);
  } finally { S.busy[key] = false; S.draftsKey = ""; await refresh(true); }
}

const DAY_FMT = (iso) => iso.slice(0, 10);
function viewLedger(m) {
  const events = S.audit;
  const types = [...new Set(events.map((e) => e.event_type))].sort();
  const phaseOf = (e) => e.payload?.phase ?? (typeof e.payload?.operation === "string" ? Number(e.payload.operation.split(":")[0].replace("phase-", "")) : e.payload?.current_phase ?? "");
  const shown = events.filter((e) => (!S.ledger.event || e.event_type === S.ledger.event) && (S.ledger.phase === "" || String(phaseOf(e)) === S.ledger.phase)).slice(-400).reverse();
  let lastDay = "";
  const rows = shown.map((e) => {
    const d = DAY_FMT(e.timestamp);
    const header = d !== lastDay ? `<tr class="day"><td colspan="5">${esc(day(e.timestamp))}</td></tr>` : "";
    lastDay = d;
    const payload = { ...e.payload }; delete payload.phase;
    const human = e.event_type === "checkpoint_approved";
    const detail = human ? `<span class="stamp" role="img" aria-label="Signed by a person">SIGNED <span>${esc(e.payload.scope?.checkpoint || "")}</span></span>`
      : esc(Object.entries(payload).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ")).slice(0, 220);
    return `${header}<tr><td class="num mono">${e.sequence}</td><td class="mono">${esc(clock(e.timestamp))}</td>
      <td><span class="event-name ev-${esc(e.event_type)}" title="${esc(e.event_type)}">${esc(eventWords(e.event_type))}</span></td><td class="num mono">${esc(phaseOf(e))}</td><td class="mono">${detail}</td></tr>`;
  }).join("");
  return `<div class="view-head"><h1>History</h1><p>Every change to the build, in a log that shows if anyone edits it.</p></div>
    <div class="chain">${sig(m.audit.ok ? "clear" : "danger", m.audit.ok ? "history log intact" : "history log damaged")}
      <b>${m.audit.ok ? "History log intact" : "History log damaged"}</b><span>${m.audit.sequence} events</span><span class="mono" title="Hash of the latest entry">latest ${esc(short(m.audit.head, 16))}</span>
      ${m.audit.error ? `<span class="stop-detail">${esc(m.audit.error)}</span>` : ""}</div>
    <div class="filters">
      <div class="field"><label for="f-phase">Phase</label><select id="f-phase" data-filter="phase"><option value="">All phases</option>
        ${m.phases.map((p) => `<option value="${p.number}" ${S.ledger.phase === String(p.number) ? "selected" : ""}>${p.number} · ${esc(p.name)}</option>`).join("")}</select></div>
      <div class="field"><label for="f-event">Event</label><select id="f-event" data-filter="event"><option value="">All events</option>
        ${types.map((t) => `<option value="${esc(t)}" ${S.ledger.event === t ? "selected" : ""}>${esc(eventWords(t))}</option>`).join("")}</select></div>
      <p class="muted">${shown.length < events.length ? `Showing ${shown.length} of ${events.length}, newest first.` : `${events.length} events, newest first.`}</p>
    </div>
    ${shown.length ? `<div class="table-wrap"><table><thead><tr><th class="num">#</th><th>Time</th><th>Event</th><th class="num">Phase</th><th>Detail</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="panel"><p class="empty">No events match these filters.</p></div>`}`;
}

function docSettings(m) {
  const d = m.documentation;
  if (!d) return "";
  const who = (r) => [r?.vendor, r?.model_family, r?.prompt_lineage].filter(Boolean).join(" · ");
  return `<h2 class="h2 gap">Docs <small>from build.yaml, ${esc(configSource(m.config.source))}</small></h2>
    <dl class="kv panel panel-pad"><dt>Mode</dt><dd>${esc(d.mode)}</dd><dt>Paths</dt><dd>${esc(d.paths.join(" · "))}</dd>
      ${d.governed_inside.length ? `<dt>Pinned files inside</dt><dd>${esc(d.governed_inside.join(" · "))} (no agent can edit them)</dd>` : ""}
      ${d.changelog ? `<dt>Changelog</dt><dd>${esc(d.changelog)} · under "${esc(d.unreleased_heading)}"</dd>` : ""}
      ${d.forbidden_phrases.length ? `<dt>Banned phrases</dt><dd>${esc(d.forbidden_phrases.join(" · "))}</dd>` : ""}
      <dt>Send-backs</dt><dd>up to ${d.max_attempts} per try</dd>
      <dt>Docs writer</dt><dd>${esc(who(d.documenter))}${d.documenter?.derived_from ? " (the implementer's family)" : ""}</dd>
      <dt>Brief</dt><dd>${esc(d.brief)}</dd></dl>
    ${d.warnings.map((w) => `<p class="note panel">Warning: ${esc(w)}. Set <code>roles.documenter</code> to another model family, commit, and pin the new commit.</p>`).join("")}`;
}

// A long nested path keeps its root and its last folder: ~/.claude/skills/…/aristotle-first-principles.
const shortPath = (p) => { const parts = p.split("/"); return parts.length > 5 ? [...parts.slice(0, 3), "…", parts[parts.length - 1]].join("/") : p; };
const kib = (n) => n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
function skillRoleBoxes(roles, opts) {
  // opts: { data, disabled, shell, documenter }. A derived documenter takes the implementer's list.
  return SKILL_ROLES.filter(([role]) => role !== "documenter" || opts.documenter === "explicit").map(([role, label]) => {
    const blocked = role === "reviewer" && opts.shell;
    return `<label class="skill-role${blocked ? " is-blocked" : ""}"${blocked ? ` title="Runs shell commands when it loads; the reviewer is read-only"` : ""}>
      <input type="checkbox" ${opts.data}="${esc(role)}" ${roles[role] ? "checked" : ""} ${opts.disabled || blocked ? "disabled" : ""}>${esc(label)}</label>`;
  }).join("");
}

function skillsSection(m) {
  const k = S.skills;
  if (!k) return `<section class="section"><h2 class="h2">Skills</h2><div class="panel"><p class="empty">Reading installed skills…</p></div></section>`;
  if (!k.supported) return `<section class="section"><h2 class="h2">Skills</h2><p class="note panel">${esc(k.reason)}</p></section>`;
  const msg = S.skillMsg ? `<p class="skill-msg panel${S.skillMsg.ok ? "" : " is-error"}" role="status">${sig(S.skillMsg.ok ? "clear" : "danger")}<span>${esc(S.skillMsg.text)}</span></p>` : "";
  const changes = k.changes?.length ? `<p class="skill-pending panel">${sig("caution", "waiting for you")}<span><b>Not in the build yet.</b> Changed in your working tree: ${k.changes.map((c) => `<code>${esc(c)}</code>`).join(" ")}. Commit them, then pin the commit with <b>Pin this commit</b>. A run uses only what's pinned.</span></p>` : "";
  const problems = (k.problems || []).map((p) => `<p class="note panel">${sig("danger")} ${esc(p)}</p>`).join("");
  const stateAspect = { "in sync": "clear", "source changed": "caution", "edited in repository": "caution", "source missing": "danger", "repository only": "pending" };
  const declared = k.declared.length ? `<div class="table-wrap"><table class="skills"><caption class="announce">Skills in this build</caption>
    <thead><tr><th>Skill</th><th>Who gets it</th><th>Installed copy</th><th>Pinned</th><th><span class="announce">Actions</span></th></tr></thead><tbody>
    ${k.declared.map((d) => {
      const busy = S.skillBusy === d.name;
      const phases = d.phases.length ? `<span class="skill-meta">plus phase ${d.phases.map((p) => `${p.number} (${p.roles.join(", ")})`).join(", ")}</span>` : "";
      return `<tr><td><b class="mono">${esc(d.name)}</b><span class="skill-desc">${esc(d.description || (d.present ? "" : "SKILL.md missing"))}</span><span class="skill-meta mono">${esc(d.path)}/</span></td>
        <td><div class="skill-roles">${skillRoleBoxes(d.roles, { data: `data-skill-role="${esc(d.name)}" data-role`, disabled: busy, shell: d.shell_on_load, documenter: k.documenter })}</div>
          ${k.documenter === "derived" ? `<span class="skill-meta">The docs writer gets the implementer's skills.</span>` : ""}${phases}</td>
        <td>${sig(stateAspect[d.state] || "pending")} <span class="skill-state">${esc(d.state)}</span>${d.source ? `<span class="skill-meta mono">${esc(d.source)}</span>` : ""}
          ${d.state === "source changed" ? `<button class="btn quiet sm" data-skill-act="sync" data-name="${esc(d.name)}" ${busy ? "disabled" : ""}>Copy in again</button>` : ""}</td>
        <td>${d.trusted ? `${sig("clear")} <span class="skill-state">pinned</span>` : `${sig("caution", "waiting for you")} <span class="skill-state">not pinned yet</span>`}</td>
        <td class="num"><button class="btn quiet sm" data-skill-act="remove" data-name="${esc(d.name)}" ${busy ? "disabled" : ""}>Remove</button></td></tr>`;
    }).join("")}</tbody></table></div>` : `<div class="panel"><p class="empty">No skills in this build yet. Add one from the installed list below.</p></div>`;
  const filter = S.skillFilter.trim().toLowerCase();
  const installed = k.installed.filter((i) => !filter || i.name.toLowerCase().includes(filter) || i.description.toLowerCase().includes(filter));
  const rows = installed.map((i) => {
    const open = S.skillAdd[i.source];
    const where = [i.where, ...i.also].join(" · ");
    const notes = [i.large.length ? `${i.large.length} large file${i.large.length > 1 ? "s" : ""}, left out by default` : "", i.shell_on_load ? "runs shell commands when it loads: not for the reviewer" : ""].filter(Boolean);
    const head = `<li class="skill-item${open ? " is-open" : ""}"><div class="skill-head">
        <div class="skill-name"><b class="mono">${esc(i.name)}</b><span class="skill-desc">${esc(i.description)}</span>
          <span class="skill-meta"><span class="mono" title="${esc(i.source)}">${esc(shortPath(i.source))}</span> · ${esc(where)} · ${esc(kib(i.bytes))}${notes.length ? ` · ${esc(notes.join(" · "))}` : ""}</span></div>
        ${i.in_build ? `<span class="skill-in">${sig("clear")} in this build</span>` : open ? "" : `<button class="btn quiet sm" data-skill-act="open" data-source="${esc(i.source)}">Add…</button>`}</div>`;
    if (!open) return head + "</li>";
    const busy = S.skillBusy === i.source;
    const ready = Object.values(open.roles).some(Boolean);
    return head + `<div class="skill-add"><fieldset><legend>Who gets it</legend><div class="skill-roles">
        ${skillRoleBoxes(open.roles, { data: `data-add-role="${esc(i.source)}" data-role`, disabled: busy, shell: i.shell_on_load, documenter: k.documenter })}</div>
        <p class="hint">The reviewer gets only skills named for it.</p></fieldset>
      <div class="field"><label for="ex-${esc(i.name)}">Leave out</label><input id="ex-${esc(i.name)}" class="mono" data-add-exclude="${esc(i.source)}" value="${esc(open.exclude)}" placeholder="Nothing left out" spellcheck="false">
        <p class="hint">Globs inside the skill, comma separated.${i.large.length ? ` Large: ${esc(i.large.join(", "))}.` : ""}</p></div>
      <div class="skill-actions"><button class="btn" data-skill-act="add" data-source="${esc(i.source)}" ${busy || !ready ? "disabled" : ""}>Copy into repository</button>
        <button class="btn quiet" data-skill-act="cancel" data-source="${esc(i.source)}">Cancel</button>
        <span class="hint">Copies into <code>skills/${esc(i.name)}/</code> and updates <code>build.yaml</code>. Nothing is committed.</span></div></div></li>`;
  }).join("");
  return `<section class="section skills-section"><h2 class="h2">Skills <small>from build.yaml in your working tree</small></h2>
    ${msg}${changes}${problems}${declared}
    <div class="skills-installed"><div class="skills-installed-head"><h3 class="h3">Installed on this Mac <small>${k.installed.length} found</small></h3>
      <div class="field skills-filter"><label for="skill-filter" class="announce">Filter installed skills</label><input id="skill-filter" data-skill-filter value="${esc(S.skillFilter)}" placeholder="Filter by name or description" spellcheck="false"></div></div>
      ${rows ? `<ul class="skill-list panel">${rows}</ul>` : `<div class="panel"><p class="empty">${k.installed.length ? "No installed skill matches the filter." : "No skills found in ~/.claude/skills, ~/.codex/skills or ~/.agents/skills."}</p></div>`}</div>
  </section>`;
}

async function skillAct(key, body) {
  S.skillBusy = key; render();
  try {
    const { body: result } = await api("/api/skills", { method: "POST", body: JSON.stringify(body) });
    S.skillMsg = { ok: true, text: result.text + (result.reformatted ? " build.yaml was rewritten as two-space JSON; check the diff." : "") };
    if (body.action === "add") delete S.skillAdd[body.source];
    announce(result.text);
  } catch (error) { S.skillMsg = { ok: false, text: error.message }; announce(error.message); }
  finally { S.skillBusy = ""; S.skillsKey = ""; await loadSkills(S.model, true); render(); }
}

function viewSetup(m) {
  const t = m.trust, iso = m.isolation;
  const kernelMatch = t.kernel && t.running_kernel && t.kernel.digest === t.running_kernel.digest;
  const steps = [
    { aspect: m.config.error ? "danger" : m.config.source?.startsWith("trusted") ? "clear" : "caution", name: "build.yaml",
      what: m.config.error ? esc(m.config.error) : `Valid, read from the ${esc(configSource(m.config.source))}. Edit it in your editor, commit, then pin the commit.` },
    { aspect: t.ok ? "clear" : "danger", name: "Pinned commit",
      what: t.ok ? `Pinned to <code>${esc(short(t.governance_sha, 12))}</code>, ${t.governed_files.length} pinned files, buildctl ${esc(t.running_kernel.version)} <code>${esc(short(t.running_kernel.digest, 12))}</code>.` : esc(t.error || "Nothing pinned yet.") },
    { aspect: iso.fresh ? "clear" : iso.verified_at ? "caution" : "danger", name: "Sandbox",
      what: iso.fresh ? `Checked ${esc(ago(iso.verified_at))}. A check lasts 24 hours.` : esc(iso.error || "Not checked.") },
    { aspect: "unknown", name: "Agent logins", what: "Checked when each agent call starts. Run the check below to confirm now." },
    { aspect: m.bootstrapped ? "clear" : "pending", name: "Build", what: m.bootstrapped ? "Created." : "Not created yet. Create it once the commit is pinned and the sandbox check passes." },
  ];
  const diff = S.trustDiff;
  const diffBlock = diff && diff.from && diff.to && diff.from !== diff.to
    ? `<div class="table-wrap"><table><caption class="announce">Changes since the pinned commit</caption><thead><tr><th>File changed since ${esc(short(diff.from, 8))}</th><th class="num">Added</th><th class="num">Removed</th></tr></thead><tbody>
      ${diff.files.map((f) => `<tr><td class="mono">${esc(f.path)}</td><td class="num mono">${esc(f.added)}</td><td class="num mono">${esc(f.removed)}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">No file changes; only the commit differs.</td></tr>`}</tbody></table></div>`
    : `<p class="muted">${t.ok ? "HEAD is the pinned commit. Nothing to review." : "Nothing is pinned yet, so every pinned file at HEAD is new to buildctl."}</p>`;
  return `<div class="view-head"><h1>Setup</h1><p>Readiness, in the order buildctl checks it.</p></div>
    <ol class="ready">${steps.map((s) => `<li>${sig(s.aspect)}<b>${esc(s.name)}</b><span class="what">${s.what}</span></li>`).join("")}</ol>
    <div class="cols section">
      <section><h2 class="h2">What you can do</h2>${renderLevers(m.levers.filter((l) => SETUP_LEVERS.includes(l.action)))}</section>
      <aside><h2 class="h2">Before you pin HEAD</h2>${diffBlock}
        ${docSettings(m)}
        ${t.ok ? `<h2 class="h2 gap">Pinned programs</h2><dl class="kv panel panel-pad">${Object.entries(t.executables || {}).map(([role, e]) => `<dt>${esc(role)}</dt><dd>${esc(e.path)}<br>${esc(short(e.sha256, 24))}</dd>`).join("")}
          <dt>buildctl</dt><dd>${kernelMatch ? "matches the one running now" : "differs from the one running now"}</dd></dl>` : ""}</aside>
    </div>
    ${skillsSection(m)}`;
}

// ---------- render loop ----------
function render() {
  const m = S.model;
  if (!m) return;
  S.renderedHeartbeat = heartbeatStatus(m.heartbeat);
  renderBar(m);
  const focused = document.activeElement;
  const focusKey = focused?.dataset?.typed || focused?.dataset?.lever || focused?.dataset?.tabId || focused?.id;
  const caret = focused?.selectionStart;
  const view = m.draft ? viewDraft : { line: viewLine, stop: viewStop, phases: viewPhases, ledger: viewLedger, setup: viewSetup, plan: viewPlan, drafts: viewDrafts, lessons: viewLessons }[S.route.view] || viewPlan;
  const main = $("#main");
  const warning = m.checkout_warning ? `<p class="checkout-warning" role="alert">${esc(m.checkout_warning)}</p>` : "";
  main.innerHTML = warning + view(m);
  S.newActivityRows.clear();
  for (const el of main.querySelectorAll("[data-w]")) el.style.width = `${Math.max(0.02, Number(el.dataset.w)) * 100}%`;
  for (const el of main.querySelectorAll("[data-cell]")) {
    const key = el.dataset.cell, value = el.textContent;
    if (S.cells[key] !== undefined && S.cells[key] !== value) el.classList.add("cell-changed");
    S.cells[key] = value;
  }
  if (focusKey) {
    const target = main.querySelector(`[data-typed="${CSS.escape(focusKey)}"]`) || main.querySelector(`[data-lever="${CSS.escape(focusKey)}"]`)
      || main.querySelector(`[data-tab-id="${CSS.escape(focusKey)}"]`) || document.getElementById(focusKey);
    if (target && main.contains(target)) { target.focus(); if (caret != null && target.setSelectionRange) target.setSelectionRange(caret, caret); }
  }
  tick();
}

function tick() {
  const h = S.model?.heartbeat;
  const now = heartbeatNow();
  if (S.model && heartbeatStatus(h, now) !== S.renderedHeartbeat) {
    render();
    return;
  }
  for (const el of document.querySelectorAll("[data-progress-start]")) {
    const end = el.dataset.until ? Date.parse(el.dataset.until) : now;
    const seconds = Math.max(0, Math.floor((end - Date.parse(el.dataset.progressStart)) / 1000));
    const hours = Math.floor(seconds / 3600);
    el.textContent = `${hours ? hours + "h " : ""}${Math.floor(seconds / 60) % 60}m ${pad(seconds % 60)}s`;
  }
  for (const el of document.querySelectorAll("[data-heartbeat-message]")) el.textContent = heartbeatMessage(h, now);
  for (const el of document.querySelectorAll("[data-since]")) el.textContent = span(el.dataset.since, el.dataset.until);
}

function fingerprint(m) {
  const copy = { ...m, generated_at: null, isolation: { ...m.isolation, age_hours: Math.round((m.isolation.age_hours || 0) * 60) } };
  if (m.heartbeat && ["working", "quiet"].includes(m.heartbeat.status)) {
    copy.heartbeat = { ...m.heartbeat, at: null, last_activity_at: null };
  }
  return JSON.stringify(copy);
}

async function refresh(force = false) {
  try {
    const { body } = await api("/api/model");
    S.serverClock = { at: Date.parse(body.generated_at), received: performance.now() };
    const fp = fingerprint(body);
    const changed = force || fp !== S.fingerprint;
    S.model = body; S.fingerprint = fp; S.error = null;
    if (S.route.view === "ledger" || S.audit.length === 0 || body.audit.sequence > S.auditSeq) await loadAudit(body.audit.sequence);
    if (S.route.view === "setup") { await loadTrustDiff(body); if (await loadSkills(body)) render(); }
    const activityChanged = await loadActivity(body);
    const docsChanged = await loadDocs(body);
    const draftsChanged = await loadDrafts();
    const lessonsChanged = await loadLessons();
    if (changed || activityChanged || docsChanged || draftsChanged || lessonsChanged) render();
  } catch (error) {
    if (error.status === 401) {
      $("#main").innerHTML = `<div class="panel"><div class="empty"><p>${sig("danger", "refused")} This tab has no console token.</p><p>Open the link <code>buildctl-ui</code> printed in your terminal. The token in it is what lets this page read the build.</p></div></div>`;
    } else if (!S.error) {
      S.error = error;
      $("#bar-aspect").innerHTML = `${sig("unknown", "unreachable", "lg")}<span><b>Console unreachable</b><br><span class="mono">${esc(error.message)}</span></span>`;
    }
  }
}

async function loadActivity(m) {
  const number = m.evidence?.recording && S.route.view !== "ledger" && S.route.view !== "setup" ? activityPhase(m) : null;
  if (number == null) {
    const had = S.activity != null;
    S.activity = null; S.activityKey = "";
    return had;
  }
  const { body } = await api(`/api/activity?phase=${number}`);
  const key = JSON.stringify(body);
  if (key === S.activityKey) return false;
  if (S.activity?.phase === body.phase && $("[data-activity-phase]")?.dataset.activityPhase === String(body.phase)) {
    const known = new Set(S.activity.rows.map(activityRowKey));
    S.newActivityRows = new Set(body.rows.map(activityRowKey).filter((id) => !known.has(id)));
  }
  S.activity = body; S.activityKey = key;
  return true;
}

const activityRowKey = (row) => JSON.stringify([row.record, row.seq]);

async function loadDocs(m) {
  // Only where a Docs tab can show; each read runs git for every documented file.
  const number = S.route.view === "stop" || S.route.view === "phases" ? activityPhase(m) : null;
  const p = number != null ? phaseByNumber(number) : null;
  if (!p || !p.documentation || p.documentation === "off" || !p.doc_passes) {
    const had = S.docs != null;
    S.docs = null; S.docsKey = "";
    return had;
  }
  try {
    const { body } = await api(`/api/documentation?phase=${number}`);
    const key = JSON.stringify(body);
    if (key === S.docsKey) return false;
    S.docs = body; S.docsKey = key;
    return true;
  } catch { return false; }
}

async function loadAudit(head) {
  if (head < S.auditSeq) { S.audit = []; S.auditSeq = 0; }
  while (S.auditSeq < head) {
    const { body } = await api(`/api/audit?after=${S.auditSeq}&limit=2000`);
    if (!body.length) break;
    S.audit.push(...body);
    S.auditSeq = body[body.length - 1].sequence;
  }
  if (S.audit.length > 6000) S.audit = S.audit.slice(-6000);
}

async function loadSkills(m, force = false) {
  // Read when Setup is open: it walks the installed skill folders and runs git status.
  const key = `${m.repo.head_sha}`;
  if (!force && key === S.skillsKey) return false;
  S.skillsKey = key;
  try { S.skills = (await api("/api/skills")).body; } catch (error) { S.skills = { supported: true, error: error.message, declared: [], installed: [] }; }
  return true;
}

async function loadTrustDiff(m) {
  const key = `${m.trust.governance_sha}:${m.repo.head_sha}`;
  if (key === S.trustDiffKey) return;
  S.trustDiffKey = key;
  try { S.trustDiff = (await api("/api/trust-diff")).body; } catch { S.trustDiff = null; }
}

function parseRoute() {
  const [, view = "plan", arg = null] = (location.hash.replace(/^#/, "") || "/plan").split("/");
  S.route = { view, arg };
  if (view !== "stop" && view !== "phases") S.artifact = null;
}

// ---------- events ----------
document.addEventListener("toggle", (event) => {
  const key = event.target?.dataset?.docOpen;
  if (key) S.docOpen[key] = event.target.open;
  const brief = event.target?.dataset?.brief;
  if (brief && event.target.isConnected) {
    if (event.target.open) openBriefs.add(brief);
    else openBriefs.delete(brief);
  }
}, true);
document.addEventListener("click", async (event) => {
  if (event.target.closest("[data-dismiss-receipt]")) { S.signed = null; render(); return; }
  const draft = event.target.closest("[data-draft-open],[data-draft-cancel],[data-draft-sign],[data-draft-discard],[data-draft-make]");
  if (draft) {
    const ds = draft.dataset;
    if (ds.draftOpen) { const key = ds.draftOpen === "make" ? "drafts-make" : `draft:${ds.draftOpen}`; S.open[key] = true; delete S.results[key]; render(); $(`[data-typed="${CSS.escape(key)}"]`)?.focus(); }
    else if (ds.draftCancel) { const key = ds.draftCancel === "make" ? "drafts-make" : `draft:${ds.draftCancel}`; S.open[key] = false; S.typed[key] = ""; render(); }
    else if (ds.draftSign) { const d = S.drafts.runs.flatMap((r) => r.drafts).find((x) => x.id === ds.draftSign); const key = `draft:${ds.draftSign}`;
      if (d) draftPull(key, { action: "approve", draft: d.id, digest: d.digest, confirm: S.typed[key] || "" }, { stampOnOk: true }); }
    else if (ds.draftDiscard) draftPull(`draft:${ds.draftDiscard}`, { action: "discard", draft: ds.draftDiscard });
    else if (draft.hasAttribute("data-draft-make")) draftPull("drafts-make", { action: "make", confirm: S.typed["drafts-make"] || "" });
    return;
  }
  const sk = event.target.closest("[data-skill-act]");
  if (sk) {
    const { skillAct: act, source, name } = sk.dataset;
    const item = S.skills?.installed.find((i) => i.source === source);
    if (act === "open" && item) { S.skillAdd[source] = { roles: { implementer: true, reviewer: false, documenter: false }, exclude: item.suggested_exclude.join(", ") }; S.skillMsg = null; render(); }
    else if (act === "cancel") { delete S.skillAdd[source]; render(); }
    else if (act === "add" && item) { const o = S.skillAdd[source];
      skillAct(source, { action: "add", source, roles: o.roles, exclude: o.exclude.split(",").map((x) => x.trim()).filter(Boolean) }); }
    else if (act === "remove") skillAct(name, { action: "remove", name });
    else if (act === "sync") skillAct(name, { action: "sync", name });
    return;
  }
  if (event.target.closest("[data-fold]")) { S.planOpen = !S.planOpen; render(); $("[data-fold]")?.focus(); return; }
  const t = event.target.closest("[data-lever],[data-sign],[data-cancel],[data-tab],[data-goto],[data-phase],[data-artifact],[data-record]");
  if (!t) return;
  if (t.dataset.lever) {
    const key = t.dataset.lever;
    const lever = S.model.levers.find((l) => leverKey(l) === key);
    if (!lever || !lever.enabled || S.busy[key]) return;
    if (lever.action === "decide") { S.open[key] = !S.open[key]; render(); $(`[data-answer]`)?.focus(); }
    else if (lever.confirm) {
      S.open[key] = !S.open[key];
      if (lever.confirm.kind === "phase_cost") {
        S.costGrantGeneration = S.model.state.generation;
        S.typed[key] = "";
      }
      render();
      $(`[data-typed="${CSS.escape(key)}"]`)?.focus();
    }
    else pull(key);
  } else if (t.dataset.sign) {
    pull(t.dataset.sign);
  } else if (t.dataset.cancel) {
    S.open[t.dataset.cancel] = false; S.typed[t.dataset.cancel] = ""; render(); $(`[data-lever="${CSS.escape(t.dataset.cancel)}"]`)?.focus();
  } else if (t.dataset.tab) {
    S.tab[t.dataset.tab] = t.dataset.tabId; render();
  } else if (t.dataset.goto) {
    location.hash = t.dataset.goto;
  } else if (t.dataset.phase) {
    location.hash = `#/phases/${t.dataset.phase}`;
  } else if (t.dataset.record) {
    const seq = Number(t.dataset.seq), record = t.dataset.record, phase = S.activity?.phase;
    try {
      const { body } = await api(`/api/record?phase=${phase}&record=${encodeURIComponent(record)}&seq=${seq}`);
      S.recordRow = { record, seq, text: body.map((row) => `${row.at}  ${row.stream}${row.redacted ? "  [redacted]" : ""}\n${row.text}`).join("\n\n") };
    } catch (error) { S.recordRow = { record, seq, text: error.message }; }
    render();
  } else if (t.dataset.artifact) {
    try {
      const { body } = await api(`/api/artifact?path=${encodeURIComponent(t.dataset.artifact)}`);
      let text = body.text;
      try { text = JSON.stringify(JSON.parse(text), null, 2); } catch { /* not JSON */ }
      S.artifact = { path: t.dataset.artifact, text };
    } catch (error) { S.artifact = { path: t.dataset.artifact, text: error.message }; }
    render();
  }
});

document.addEventListener("input", (event) => {
  if (event.target.dataset?.addExclude !== undefined) { const o = S.skillAdd[event.target.dataset.addExclude]; if (o) o.exclude = event.target.value; return; }
  if (event.target.dataset?.skillFilter !== undefined) { S.skillFilter = event.target.value; render(); $("#skill-filter")?.focus(); return; }
  const key = event.target.dataset?.typed;
  if (!key) return;
  S.typed[key] = event.target.value;
  if (key === "decide-text") {
    const button = $(`[data-sign="decide"]`);
    if (button) button.disabled = !decisionReady();
    return;
  }
  if (event.target.dataset.want !== undefined) {
    const match = event.target.value.trim().toLowerCase() === event.target.dataset.want.toLowerCase();
    const button = key === "drafts-make" ? $("[data-draft-make]") : $(`[data-draft-sign="${CSS.escape(key.slice(6))}"]`);
    if (button) button.disabled = !match;
    event.target.setAttribute("aria-invalid", event.target.value && !match ? "true" : "false");
    return;
  }
  const lever = S.model.levers.find((l) => leverKey(l) === key);
  const c = lever?.confirm;
  if (!c) return;
  const match = ceremonyMatches(c, event.target.value);
  const button = $(`[data-sign="${CSS.escape(key)}"]`);
  if (button) button.disabled = !match;
  event.target.setAttribute("aria-invalid", event.target.value && !match ? "true" : "false");
  const hint = $(`#hint-${CSS.escape(key)}`);
  if (hint) hint.textContent = event.target.value && !match ? (c.kind === "phase_cost" ? "Enter a dollar amount greater than zero." : "Doesn't match yet.") : match ? "Matches. Confirming writes it to the history log." : "If anything changes before you confirm, buildctl refuses it.";
});

document.addEventListener("change", (event) => {
  const ds = event.target.dataset || {};
  if (ds.skillRole !== undefined) {
    const d = S.skills?.declared.find((x) => x.name === ds.skillRole);
    if (d) skillAct(d.name, { action: "roles", name: d.name, roles: { ...d.roles, [ds.role]: event.target.checked } });
    return;
  }
  if (ds.addRole !== undefined) { const o = S.skillAdd[ds.addRole]; if (o) { o.roles[ds.role] = event.target.checked; render(); } return; }
  if (event.target.dataset?.draftRun !== undefined) { S.draftRun = event.target.value; S.tab.drafts = ""; render(); return; }
  if (event.target.dataset?.draftMilestone !== undefined) { S.draftMilestone = event.target.value; S.typed["drafts-make"] = ""; render(); return; }
  if (event.target.dataset?.answer) { S.decision.answer = event.target.dataset.answer; render(); $(`[data-answer="${event.target.dataset.answer}"]`)?.focus(); return; }
  const f = event.target.dataset?.filter;
  if (f) { S.ledger[f] = event.target.value; render(); }
});

document.addEventListener("keydown", (event) => {
  const t = event.target;
  if ((event.key === "Enter" || event.key === " ") && (t.dataset?.goto || t.dataset?.phase || t.dataset?.artifact || t.dataset?.record)) { event.preventDefault(); t.click(); return; }
  if (event.key === "Enter" && t.dataset?.typed) {
    const k = t.dataset.typed;
    const b = k === "drafts-make" ? $("[data-draft-make]") : k.startsWith("draft:") ? $(`[data-draft-sign="${CSS.escape(k.slice(6))}"]`) : $(`[data-sign="${CSS.escape(k)}"]`);
    if (b && !b.disabled) b.click(); return; }
  if (event.key === "Escape" && t.dataset?.typed && (t.dataset.typed === "drafts-make" || t.dataset.typed.startsWith("draft:"))) {
    $(`[data-draft-cancel="${t.dataset.typed === "drafts-make" ? "make" : CSS.escape(t.dataset.typed.slice(6))}"]`)?.click(); return; }
  if (event.key === "Escape" && t.dataset?.typed) { $(`[data-cancel="${CSS.escape(t.dataset.typed)}"]`)?.click(); return; }
  if (t.getAttribute?.("role") === "tab" && (event.key === "ArrowRight" || event.key === "ArrowLeft")) {
    const all = [...t.parentElement.querySelectorAll("[role=tab]")];
    const next = all[(all.indexOf(t) + (event.key === "ArrowRight" ? 1 : all.length - 1)) % all.length];
    S.tab[next.dataset.tab] = next.dataset.tabId; render(); $(`[data-tab-id="${next.dataset.tabId}"]`)?.focus(); return;
  }
  if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName) || event.metaKey || event.ctrlKey || event.altKey) return;
  const routes = { 1: "plan", 2: "line", 3: "stop", 4: "phases", 5: "ledger", 6: "setup", 7: "drafts", 8: "lessons" };
  if (routes[event.key]) location.hash = `#/${routes[event.key]}`;
});

window.addEventListener("hashchange", () => { parseRoute(); render(); $("#main").focus({ preventScroll: true }); refresh(); });
let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(render, 150); });

// ---------- start ----------
(function start() {
  const match = location.hash.match(/token=([\w-]+)/);
  try {
    const landing = (location.hash.match(/&r=([\w/]+)/) || [])[1] || "/plan";
    if (match) { sessionStorage.setItem("buildctl-token", match[1]); history.replaceState(null, "", location.pathname + "#" + landing); }
    S.token = match ? match[1] : sessionStorage.getItem("buildctl-token") || "";
  } catch { S.token = match ? match[1] : ""; if (match) history.replaceState(null, "", location.pathname + "#/plan"); }
  parseRoute();
  refresh().then(() => {
    if (S.model && !S.model.bootstrapped && ["plan", "line"].includes(S.route.view)) location.hash = "#/setup";
  });
  setInterval(refresh, 2000);
  setInterval(tick, 1000);
})();
