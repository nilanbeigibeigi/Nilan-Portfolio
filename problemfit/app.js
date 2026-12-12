// ProblemFit front-end — plain JavaScript, no build step.
const $ = (s) => document.querySelector(s);
const LABELS = ["No evidence", "Adjacent", "Transferable", "Direct", "Proven"];
const CAP_LABELS = {
  process_automation: "Process automation", data_reconciliation: "Data reconciliation",
  operations_domain: "Operations know-how", customer_communication: "Customer communication",
  decision_analytics: "Decision analytics", change_adoption: "Change & adoption",
  systems_integration: "Systems integration", software_engineering: "Software building",
  ml_ai: "ML / AI", stakeholder_leadership: "Leadership", cost_reduction: "Cost reduction",
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Backend: the FastAPI server by default, or the in-browser Python engine (window.PF_BACKEND) on the static demo.
async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
  return r.json();
}
const backend = window.PF_BACKEND || {
  demo: async () => (await fetch("/api/demo")).json(),
  run: (body) => post("/api/run", body),
  structure: (body) => post("/api/brief/structure", body),
  extract: async (files) => {
    const fd = new FormData(); [...files].forEach((f) => fd.append("files", f));
    return (await fetch("/api/extract-text", { method: "POST", body: fd })).json();
  },
};

const state = { brief: { company: "", role_title: "", context: "", problems: [], ats_keywords: [] }, resumes: [], result: null, selected: null };

// ---------------------------------------------------------------- problems
function renderProblems() {
  $("#company").value = state.brief.company;
  $("#role").value = state.brief.role_title;
  $("#problems").innerHTML = state.brief.problems.map((p, i) => `
    <div class="problem" data-i="${i}">
      <span class="pid">${esc(p.id)}</span>
      <div class="fields">
        <input class="title" data-k="title" value="${esc(p.title)}" placeholder="Problem in one line">
        <textarea data-k="description" placeholder="What's happening, how often, what it costs">${esc(p.description)}</textarea>
        <input data-k="success_looks_like" value="${esc(p.success_looks_like)}" placeholder="Solved looks like…">
        <div class="caps">${(p.capabilities || []).map((c) => CAP_LABELS[c] || c).join(" · ") || "capabilities inferred automatically"}</div>
      </div>
      <select data-k="priority">${["critical", "high", "medium", "low"].map((x) => `<option ${x === p.priority ? "selected" : ""}>${x}</option>`).join("")}</select>
      <button class="x" title="Remove">×</button>
    </div>`).join("");
}
$("#problems").addEventListener("input", (e) => {
  const row = e.target.closest(".problem"); if (!row) return;
  state.brief.problems[row.dataset.i][e.target.dataset.k] = e.target.value;
});
$("#problems").addEventListener("click", (e) => {
  if (!e.target.classList.contains("x")) return;
  state.brief.problems.splice(e.target.closest(".problem").dataset.i, 1);
  state.brief.problems.forEach((p, i) => (p.id = `P${i + 1}`));
  renderProblems();
});
$("#addProblem").onclick = () => {
  state.brief.problems.push({ id: `P${state.brief.problems.length + 1}`, title: "", description: "", success_looks_like: "", capabilities: [], priority: "high" });
  renderProblems();
};
$("#company").oninput = (e) => (state.brief.company = e.target.value);
$("#role").oninput = (e) => (state.brief.role_title = e.target.value);

$("#structure").onclick = async () => {
  const raw = $("#rawBrief").value.trim(); if (!raw) return;
  status("Structuring problems…");
  const b = await call(() => backend.structure({ company: state.brief.company || "My company", role: state.brief.role_title || "New role", raw, provider: $("#provider").value }));
  if (b) { state.brief.problems = b.problems; renderProblems(); status(`${b.problems.length} problems created — edit them as needed.`); }
};

// ---------------------------------------------------------------- resumes
function renderResumes() {
  $("#resumeList").innerHTML = state.resumes.map((r, i) =>
    `<li>${esc(r.filename || `Resume ${i + 1}`)} <button data-i="${i}" title="Remove">×</button></li>`).join("");
}
$("#resumeList").onclick = (e) => { if (e.target.dataset.i) { state.resumes.splice(e.target.dataset.i, 1); renderResumes(); } };
async function addFiles(files) {
  status("Reading files…");
  const out = await call(() => backend.extract(files));
  if (out) { state.resumes.push(...out.filter((x) => x.text.trim())); renderResumes(); status(""); }
}
$("#files").onchange = (e) => addFiles(e.target.files);
const drop = $("#drop");
drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); };
$("#addPaste").onclick = () => {
  const t = $("#paste").value.trim(); if (!t) return;
  state.resumes.push({ text: t, filename: t.split("\n")[0].slice(0, 30) || "Pasted resume" });
  $("#paste").value = ""; renderResumes();
};

// ---------------------------------------------------------------- run
const status = (t) => ($("#status").textContent = t);
async function call(fn) {
  try { return await fn(); } catch (e) { status("⚠ " + (e.message || e)); return null; }
}
$("#run").onclick = async () => {
  $("#run").disabled = true; status("Redacting, extracting evidence, judging each problem…");
  const res = await call(() => backend.run({ brief: state.brief, resumes: state.resumes, provider: $("#provider").value, blind: $("#blind").checked }));
  $("#run").disabled = false;
  if (!res) return;
  status(""); state.result = res; state.selected = res.reports[0]?.candidate_id; renderResults();
  $("#results").scrollIntoView({ behavior: "smooth" });
};

$("#loadDemo").onclick = async () => {
  status("Loading demo…");
  const d = await call(() => backend.demo()); if (!d) return;
  state.brief = d.brief; state.resumes = d.resumes; renderProblems(); renderResumes();
  status("Demo loaded: a fictional freight company and 5 synthetic resumes.");
};

// ---------------------------------------------------------------- results
const who = (r) => r.real_name || r.display_label;

function renderResults() {
  const { brief, reports, provider, audit } = state.result;
  $("#results").hidden = false;
  $("#resultMeta").textContent = `${reports.length} candidates × ${brief.problems.length} problems · reasoning: ${provider}`;
  const atsOrder = [...reports].sort((a, b) => b.keyword_baseline - a.keyword_baseline).map((r) => r.candidate_id);

  $("#matrix").innerHTML = `
    <tr><th></th><th>Candidate</th>
      ${brief.problems.map((p) => `<th class="prob"><b>${esc(p.id)}</b>${esc(p.title)}</th>`).join("")}
      <th>Problem fit</th><th>Keyword ATS</th></tr>
    ${reports.map((r, i) => {
      const atsRank = atsOrder.indexOf(r.candidate_id) + 1, delta = atsRank - (i + 1);
      const shift = delta > 0 ? `<span class="shift up">▲${delta}</span>` : delta < 0 ? `<span class="shift down">▼${-delta}</span>` : "";
      return `<tr class="cand ${r.candidate_id === state.selected ? "sel" : ""}" data-id="${r.candidate_id}">
        <td class="rank">#${i + 1}</td><td class="name">${esc(who(r))}</td>
        ${r.matches.map((m) => `<td class="cell"><span class="l${m.level}" title="${esc(m.reasoning)}">${LABELS[m.level]}</span></td>`).join("")}
        <td><div class="score">${r.overall.toFixed(0)}</div><div class="bar"><i style="width:${r.overall}%"></i></div></td>
        <td class="ats">${r.keyword_baseline.toFixed(0)} · was #${atsRank}${shift}</td></tr>`;
    }).join("")}`;
  document.querySelectorAll("tr.cand").forEach((tr) => (tr.onclick = () => { state.selected = tr.dataset.id; renderResults(); }));

  // the "aha" sentence: where keyword ranking and problem ranking disagree most
  const top = reports[0], atsTop = reports.find((r) => r.candidate_id === atsOrder[0]);
  $("#insight").innerHTML = top.candidate_id === atsTop.candidate_id
    ? `Keyword matching and problem matching agree on <b>${esc(who(top))}</b> this time.`
    : `A keyword ATS would put <b>${esc(who(atsTop))}</b> first (${atsTop.keyword_baseline.toFixed(0)}% keyword match). Looking at what each person actually solved,
       <b>${esc(who(top))}</b> ranks first — with only a ${top.keyword_baseline.toFixed(0)}% keyword match.`;

  renderDetail(reports.find((r) => r.candidate_id === state.selected));
  $("#audit").innerHTML = audit.map((a) => `<li>${esc(a)}</li>`).join("");
}

function renderDetail(r) {
  if (!r) return ($("#detail").innerHTML = "");
  const pmap = Object.fromEntries(state.result.brief.problems.map((p) => [p.id, p]));
  const ev = Object.fromEntries(r.evidence.map((e) => [e.id, e]));
  const quote = (e) => `<div class="quote">“${esc(e.source_text)}”
      <span class="tag ${e.ownership === "led" ? "good" : ""}">${e.ownership}</span>
      ${e.has_metric ? '<span class="tag good">measured</span>' : ""}<span class="tag">${e.section}</span></div>`;

  $("#detail").innerHTML = `<div class="panel">
    <div class="panel-head">
      <h3>${esc(who(r))}</h3>
      <div class="kpis">
        <div><b>${r.overall.toFixed(0)}</b>problem fit</div>
        <div><b>${Math.round(r.confidence * 100)}%</b>evidence confidence</div>
        <div><b>${r.keyword_baseline.toFixed(0)}</b>keyword ATS</div>
      </div>
    </div>
    <p class="summary">${esc(r.summary)}</p>
    <div class="cols">
      <div><h4>Strengths</h4><ul>${r.strengths.map((s) => `<li>${esc(s)}</li>`).join("") || "<li>None at direct level</li>"}</ul></div>
      <div><h4>Risks to check</h4><ul>${r.risks.map((s) => `<li>${esc(s)}</li>`).join("") || "<li>None flagged</li>"}</ul></div>
    </div>
    ${r.matches.map((m) => `<div class="pm">
      <div><span class="lv l${m.level}">${LABELS[m.level]}</span><div class="ats" style="margin-top:6px">${m.score.toFixed(0)}/100</div></div>
      <div>
        <h5>${esc(m.problem_id)} · ${esc(pmap[m.problem_id].title)}</h5>
        <p>${esc(m.reasoning)}</p>
        ${m.evidence_ids.slice(0, 2).map((id) => (ev[id] ? quote(ev[id]) : "")).join("")}
        ${m.gap ? `<p class="gap">Gap: ${esc(m.gap)}</p>` : ""}
        <p class="probe">${esc(m.interview_probe)}</p>
      </div></div>`).join("")}
  </div>`;
}

renderProblems();
