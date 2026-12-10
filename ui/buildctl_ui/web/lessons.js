/* The lesson decision keeps the draft and nonce the operator opened. */
const L = { view: null, decision: null, busy: false, result: null, read: 0 };

async function loadLessons() {
  if (S.route.view !== "lessons" || L.busy) return false;
  const read = ++L.read;
  let next;
  try { next = (await api("/api/lessons")).body; }
  catch (error) { next = { error: error.message }; }
  if (read !== L.read || L.busy || JSON.stringify(next) === JSON.stringify(L.view)) return false;
  L.view = next;
  return true;
}

function lessonText(row) {
  return `<p class="lesson-body">${esc(row.body)}</p>
    ${row.details.length ? `<ul>${row.details.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>` : ""}
    ${row.checkout ? `<p>Shared checkout <code>${esc(row.checkout)}</code></p>` : ""}`;
}

function lessonDecision(d, answers) {
  return `<div class="ceremony" role="group" aria-label="Decide this draft">
    <fieldset class="answers" ${L.busy ? "disabled" : ""}><legend>How do you want to decide?</legend>
      ${answers.map(([id, label, hint]) => `<label class="answer"><input type="radio" id="lesson-answer-${id}" name="lesson-answer" value="${id}" data-lesson-answer ${d.answer === id ? "checked" : ""}>
        <span><b>${esc(label)}</b><span class="hint">${esc(hint)}</span></span></label>`).join("")}
    </fieldset>
    ${d.answer === "edit" ? `<div class="field"><label for="lesson-markdown">Revised lesson (Markdown)</label>
      <textarea id="lesson-markdown" data-lesson-field="markdown" rows="12" ${L.busy ? "disabled" : ""}>${esc(d.markdown)}</textarea></div>` : ""}
    <div class="field"><label for="lesson-note">A note for the record (optional)</label>
      <textarea id="lesson-note" data-lesson-field="note" rows="3" ${L.busy ? "disabled" : ""}>${esc(d.note)}</textarea></div>
    <div class="ceremony-row"><button class="btn sign" data-lesson-submit ${!d.answer || L.busy ? "disabled" : ""}>Record my decision</button>
      <button class="btn quiet" data-lesson-cancel ${L.busy ? "disabled" : ""}>Cancel</button></div></div>`;
}

function viewLessons() {
  const head = '<div class="view-head"><h1>Lessons</h1></div>';
  const data = L.view;
  const result = L.result ? `<p class="panel panel-pad" role="${L.result.error ? "alert" : "status"}">${esc(L.result.message)}</p>` : "";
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
        `<button class="btn quiet" data-lesson-open="${esc(row.id)}" ${L.busy ? "disabled" : ""}>Decide…</button>`}</article>`).join("") ||
      '<p>No lesson drafts are waiting for a decision.</p>'}
    </section><section class="section"><h2 class="h2">Waiting to be applied</h2>
      ${data.pending.map((row) => `<article class="panel panel-pad lesson-card"><h3>${esc(row.id)} · ${esc(row.title)}</h3>${lessonText(row)}</article>`).join("") ||
        '<p>No lessons are waiting to be applied.</p>'}
      ${data.pending.length && data.apply_allowed === true ? `<button class="btn primary" data-lesson-apply ${L.busy ? "disabled" : ""}>Apply pending lessons</button>` :
        data.apply_reason ? `<p class="muted">${esc(data.apply_reason)}</p>` : ""}
    </section>`;
}

async function sendLesson(payload) {
  L.busy = true;
  L.read++;
  L.result = null;
  render();
  try {
    L.result = (await api("/api/lessons", { method: "POST", body: JSON.stringify(payload) })).body;
    if (payload.action !== "apply") L.decision = null;
  } catch (error) {
    L.result = { error: true, message: error.message };
    if (error.message.startsWith("This draft changed or was already decided.")) L.decision = null;
  } finally {
    L.busy = false;
    await loadLessons();
    render();
  }
}

document.addEventListener("click", (event) => {
  if (L.busy) return;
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

document.addEventListener("change", (event) => {
  if (!L.decision || !event.target.hasAttribute("data-lesson-answer")) return;
  L.decision.answer = event.target.value;
  render();
  document.querySelector("[data-lesson-answer]:checked")?.focus();
});

document.addEventListener("input", (event) => {
  const field = event.target.dataset.lessonField;
  if (field && L.decision) L.decision[field] = event.target.value;
});
