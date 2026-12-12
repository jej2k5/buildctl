/* The lesson decision keeps the draft and nonce the operator opened. */
const L = { view: null, decision: null, retirement: null, busy: false, result: null,
  loading: false, loaded: false };

async function loadLessons(force = false) {
  if (S.route.view !== "lessons") {
    L.loaded = false;
    return false;
  }
  // These reads can fetch project history. Do them on entry and explicit refresh.
  if (L.busy || L.loading || (!force && L.loaded)) return false;
  L.loading = true;
  L.loaded = true;
  let next;
  try { next = (await api("/api/lessons")).body; }
  catch (error) { next = { error: error.message }; }
  L.loading = false;
  L.view = next;
  if (L.retirement && !next.lessons?.some((row) => row.id === L.retirement.id && row.can_retire)) {
    L.retirement = null;
  }
  return true;
}

function lessonText(row) {
  return `<p class="lesson-body">${esc(row.body)}</p>
    ${row.details.length ? `<ul>${row.details.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>` : ""}
    ${row.checkout ? `<p>Shared checkout <code>${esc(row.checkout)}</code></p>` : ""}`;
}

function lessonDecision(d, answers) {
  const disabled = L.busy || L.loading;
  return `<div class="ceremony" role="group" aria-label="Decide this draft">
    <fieldset class="answers" ${disabled ? "disabled" : ""}><legend>How do you want to decide?</legend>
      ${answers.map(([id, label, hint]) => `<label class="answer"><input type="radio" id="lesson-answer-${id}" name="lesson-answer" value="${id}" data-lesson-answer ${d.answer === id ? "checked" : ""}>
        <span><b>${esc(label)}</b><span class="hint">${esc(hint)}</span></span></label>`).join("")}
    </fieldset>
    ${d.answer === "edit" ? `<div class="field"><label for="lesson-markdown">Revised lesson (Markdown)</label>
      <textarea id="lesson-markdown" data-lesson-field="markdown" rows="12" ${disabled ? "disabled" : ""}>${esc(d.markdown)}</textarea></div>` : ""}
    <div class="field"><label for="lesson-note">A note for the record (optional)</label>
      <textarea id="lesson-note" data-lesson-field="note" rows="3" ${disabled ? "disabled" : ""}>${esc(d.note)}</textarea></div>
    <div class="ceremony-row"><button class="btn sign" data-lesson-submit ${!d.answer || disabled ? "disabled" : ""}>Record my decision</button>
      <button class="btn quiet" data-lesson-cancel ${disabled ? "disabled" : ""}>Cancel</button></div></div>`;
}

function lessonCatalog(data) {
  const disabled = L.busy || L.loading ? "disabled" : "";
  const retirement = L.retirement;
  return `<section class="section"><h2 class="h2">Project and shared lessons</h2>
    ${data.lesson_message ? `<p role="status">${esc(data.lesson_message)}</p>` : ""}
    ${data.lessons.map((row) => `<article class="panel panel-pad lesson-card">
      <h3>${esc(row.id)} · ${esc(row.title)}</h3>
      ${row.details.map((line) => `<p>${esc(line)}</p>`).join("")}
      ${retirement?.id === row.id ? `<div class="ceremony">
        <div class="field"><label for="retirement-reason">Reason for retiring this lesson</label>
          <textarea id="retirement-reason" rows="3" ${disabled}>${esc(retirement.reason)}</textarea></div>
        <div class="ceremony-row"><button class="btn sign" data-lesson-retire-confirm ${disabled}>Queue retirement</button>
          <button class="btn quiet" data-lesson-retire-cancel ${disabled}>Cancel</button></div></div>` :
        row.can_retire ? `<button class="btn quiet" data-lesson-retire="${esc(row.id)}" ${disabled}>Retire…</button>` : ""}
    </article>`).join("") || (data.lesson_message ? "" : "<p>No lessons found.</p>")}
  </section>`;
}

function lessonSuggestions(data) {
  const disabled = L.busy || L.loading ? "disabled" : "";
  return `<section class="section"><h2 class="h2">Suggestions to share</h2>
    ${data.suggestion_message ? `<p role="status">${esc(data.suggestion_message)}</p>` : ""}
    ${data.suggestions.map((row) => `<article class="panel panel-pad lesson-card">
      <h3>${esc(row.lesson_id)} · ${esc(row.title)}</h3>
      <p>Share as <code>${esc(row.shared_id)}</code></p>
      <ul>${row.evidence.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
      <button class="btn primary" data-lesson-suggestion="${esc(row.id)}" data-answer="approve" ${disabled}>Approve sharing</button>
      <button class="btn quiet" data-lesson-suggestion="${esc(row.id)}" data-answer="decline" ${disabled}>Decline</button>
    </article>`).join("") || (data.suggestion_message ? "" : "<p>No lessons are suggested for sharing.</p>")}
  </section>`;
}

function viewLessons() {
  const disabled = L.busy || L.loading ? "disabled" : "";
  const head = `<div class="view-head"><h1>Lessons</h1>
    <button class="btn quiet" data-lesson-refresh ${disabled}>Refresh lessons</button></div>`;
  const data = L.view;
  const result = L.result ? `<p id="lesson-result" tabindex="-1" class="panel panel-pad" role="${L.result.error ? "alert" : "status"}">${esc(L.result.message)}</p>` : "";
  if (!data) return head + '<p class="loading">Reading lessons…</p>';
  if (data.error) return head + result + `<p role="alert">${esc(data.error)}</p>`;
  const drafts = [...data.drafts];
  const d = L.decision;
  if (d) {
    const index = drafts.findIndex((row) => row.id === d.row.id);
    if (index === -1) drafts.push(d.row);
    else drafts[index] = d.row;
  }
  return head + result + `<section class="section"><h2 class="h2">Drafts waiting for a decision</h2>
    ${drafts.map((row) => `<article class="panel panel-pad lesson-card"><h3>${esc(row.title)}</h3>
      ${lessonText(row)}
      ${row.evidence.length ? `<h4>Evidence</h4><ul>${row.evidence.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>` : ""}
      ${d?.row.id === row.id ? lessonDecision(d, data.answers) :
        `<button class="btn quiet" data-lesson-open="${esc(row.id)}" ${disabled}>Decide…</button>`}</article>`).join("") ||
      '<p>No lesson drafts are waiting for a decision.</p>'}
    </section><section class="section"><h2 class="h2">Waiting to be applied</h2>
      ${data.pending.map((row) => `<article class="panel panel-pad lesson-card"><h3>${esc(row.id)} · ${esc(row.title)}</h3>${lessonText(row)}</article>`).join("") ||
        '<p>No lessons are waiting to be applied.</p>'}
      ${data.pending.length && data.apply_allowed === true ? `<button class="btn primary" data-lesson-apply ${disabled}>Apply pending lessons</button>` :
        data.apply_reason ? `<p class="muted">${esc(data.apply_reason)}</p>` : ""}
    </section>${lessonCatalog(data)}${lessonSuggestions(data)}`;
}

async function sendLesson(payload) {
  L.busy = true;
  L.result = null;
  render();
  try {
    L.result = (await api("/api/lessons", { method: "POST", body: JSON.stringify(payload) })).body;
    if (payload.action === "retire") L.retirement = null;
    if (payload.draft) L.decision = null;
  } catch (error) {
    L.result = { error: true, message: error.message };
    if (error.message.startsWith("This draft changed or was already decided.")) L.decision = null;
  } finally {
    L.busy = false;
    const loading = loadLessons(true);
    render();
    document.querySelector("#lesson-result")?.focus();
    await loading;
    render();
  }
}

document.addEventListener("click", (event) => {
  if (L.busy || L.loading) return;
  const extra = event.target.closest("[data-lesson-refresh],[data-lesson-retire],[data-lesson-retire-confirm],[data-lesson-retire-cancel],[data-lesson-suggestion]");
  if (extra) {
    lessonCatalogAction(extra);
    return;
  }
  const button = event.target.closest("[data-lesson-open],[data-lesson-cancel],[data-lesson-submit],[data-lesson-apply]");
  if (!button) return;
  const d = L.decision;
  if (button.hasAttribute("data-lesson-apply")) {
    if (L.view?.apply_allowed === true && L.view.pending.length) sendLesson({ action: "apply" });
  } else if (button.hasAttribute("data-lesson-submit") && d?.answer) {
    sendLesson({ action: d.answer, draft: d.row.id, nonce: d.row.nonce, markdown: d.markdown, note: d.note });
  } else {
    const row = L.view?.drafts.find((item) => item.id === button.dataset.lessonOpen);
    if (row) {
      L.decision = { row, answer: "", note: "", markdown: row.markdown };
      L.result = null;
    } else if (button.hasAttribute("data-lesson-cancel")) L.decision = null;
    render();
    if (row) document.querySelector("[data-lesson-answer]")?.focus();
  }
});

function lessonCatalogAction(button) {
  if (button.hasAttribute("data-lesson-refresh")) {
    const loading = loadLessons(true);
    render();
    loading.then(render);
  } else if (button.hasAttribute("data-lesson-suggestion")) {
    const row = L.view.suggestions.find((item) => item.id === button.dataset.lessonSuggestion);
    if (row) sendLesson({ action: `suggestion-${button.dataset.answer}`, id: row.id, nonce: row.nonce });
  } else if (button.hasAttribute("data-lesson-retire-confirm") && L.retirement) {
    if (!L.retirement.reason.trim()) {
      L.result = { error: true, message: "Enter a reason for retiring this lesson." };
      render();
      document.querySelector("#retirement-reason")?.focus();
      return;
    }
    sendLesson({ action: "retire", ...L.retirement });
  } else if (button.hasAttribute("data-lesson-retire-cancel")) {
    L.retirement = null;
    render();
  } else if (L.view.lessons.some((row) => row.id === button.dataset.lessonRetire && row.can_retire)) {
    L.retirement = { id: button.dataset.lessonRetire, reason: "" };
    L.result = null;
    render();
    document.querySelector("#retirement-reason")?.focus();
  }
}

document.addEventListener("change", (event) => {
  if (!L.decision || !event.target.hasAttribute("data-lesson-answer")) return;
  L.decision.answer = event.target.value;
  render();
  document.querySelector("[data-lesson-answer]:checked")?.focus();
});

document.addEventListener("input", (event) => {
  if (event.target.id === "retirement-reason" && L.retirement) L.retirement.reason = event.target.value;
  const field = event.target.dataset.lessonField;
  if (field && L.decision) L.decision[field] = event.target.value;
});
