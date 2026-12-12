/* LabPilot UI. Everything runs locally: OCR (Tesseract.js), PDF text (pdf.js), analysis (engine.js). */
(function () {
  "use strict";
  const E = window.LabEngine;
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let rows = [];
  let place = null;

  // ---------- status / progress ----------
  function status(msg, pct) {
    $("status").textContent = msg || "";
    const bar = $("prog");
    if (pct == null) { bar.style.display = "none"; return; }
    bar.style.display = "block"; bar.firstElementChild.style.width = Math.round(pct * 100) + "%";
  }

  // ---------- input: file, drop, paste, samples ----------
  const drop = $("drop");
  drop.onclick = () => $("file").click();
  $("file").onchange = e => e.target.files[0] && handleFile(e.target.files[0]);
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => e.dataTransfer.files[0] && handleFile(e.dataTransfer.files[0]));
  $("readPaste").onclick = () => loadText($("paste").value, "pasted text");

  window.LAB_SAMPLES.forEach(s => {
    const b = document.createElement("button"); b.className = "ghost"; b.textContent = s.title;
    b.onclick = () => loadText(s.text, "fictional sample");
    $("samples").appendChild(b);
  });
  [["routine", "📷 Sample photo (routine)"], ["critical", "📷 Sample photo (critical)"]].forEach(([id, label]) => {
    const b = document.createElement("button"); b.className = "ghost"; b.textContent = label;
    b.onclick = async () => { const blob = await (await fetch(`samples/sample-${id}.png`)).blob(); handleFile(new File([blob], `sample-${id}.png`, { type: "image/png" })); };
    $("samples").appendChild(b);
  });

  async function handleFile(file) {
    try {
      let text = "";
      if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) text = await readPdf(file);
      else if (file.type.startsWith("image/")) text = await ocr(file);
      else { status("Please choose an image or a PDF."); return; }
      loadText(text, file.name);
    } catch (err) {
      console.error(err);
      status("Couldn't read that file. Try a clearer, flat, well-lit photo, or paste the text instead.");
    }
  }

  async function ocr(image) {
    if (!window.Tesseract) throw new Error("OCR library not loaded");
    status("Starting the on-device scanner…", 0.02);
    const worker = await Tesseract.createWorker("eng", 1, {
      logger: m => { if (m.status === "recognizing text") status("Reading your report on this device…", 0.1 + 0.9 * m.progress); },
    });
    await worker.setParameters({ tessedit_pageseg_mode: "6" }); // one block of text: best for lab tables
    const { data } = await worker.recognize(image);
    await worker.terminate();
    return data.text;
  }

  async function readPdf(file) {
    if (!window.pdfjsLib) throw new Error("PDF library not loaded");
    pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";
    status("Opening PDF…", 0.05);
    const pdf = await pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
    let out = "";
    for (let p = 1; p <= Math.min(pdf.numPages, 10); p++) {
      const page = await pdf.getPage(p);
      const content = await page.getTextContent();
      const lines = {};
      content.items.forEach(it => { const y = Math.round(it.transform[5] / 3); (lines[y] = lines[y] || []).push(it); });
      const pageText = Object.keys(lines).sort((a, b) => b - a)
        .map(y => lines[y].sort((a, b) => a.transform[4] - b.transform[4]).map(i => i.str).join("  ")).join("\n");
      if (pageText.replace(/\s/g, "").length > 40) out += pageText + "\n";
      else { // scanned PDF page: render and OCR it
        const vp = page.getViewport({ scale: 2 });
        const canvas = document.createElement("canvas"); canvas.width = vp.width; canvas.height = vp.height;
        await page.render({ canvasContext: canvas.getContext("2d"), viewport: vp }).promise;
        out += (await ocr(canvas)) + "\n";
      }
      status(`Read page ${p} of ${pdf.numPages}`, p / pdf.numPages);
    }
    return out;
  }

  function loadText(text, from) {
    rows = E.parseReport(text);
    status(rows.length
      ? `Found ${rows.length} test${rows.length > 1 ? "s" : ""} in ${from}. Please check them below.`
      : "No recognised lab tests found. LabPilot reads blood and chemistry reports with reference ranges. You can add tests by hand below.");
    renderReview();
    $("reviewCard").classList.remove("hidden");
    $("results").classList.add("hidden");
    $("reviewCard").scrollIntoView({ behavior: "smooth" });
  }

  // ---------- step 2: review ----------
  $("addTest").innerHTML = E.TESTS.map(t => `<option value="${t.key}">${esc(t.name)}</option>`).join("");
  $("addRow").onclick = () => {
    const t = E.TESTS.find(x => x.key === $("addTest").value);
    if (rows.some(r => r.key === t.key)) return;
    rows.push({ key: t.key, name: t.name, value: NaN, unit: "", low: null, high: null, labFlag: "" });
    renderReview();
  };

  function renderReview() {
    const num = v => (v == null || Number.isNaN(v) ? "" : v);
    $("reviewTable").tBodies[0].innerHTML = rows.map((r, i) => `<tr>
      <td><b>${esc(r.name)}</b>${r.labFlag ? ` <span class="chip unknown">lab flag ${esc(r.labFlag)}</span>` : ""}</td>
      <td><input data-i="${i}" data-f="value" inputmode="decimal" value="${num(r.value)}"></td>
      <td><input data-i="${i}" data-f="unit" value="${esc(r.unit)}"></td>
      <td><input data-i="${i}" data-f="low" inputmode="decimal" value="${num(r.low)}"></td>
      <td><input data-i="${i}" data-f="high" inputmode="decimal" value="${num(r.high)}"></td>
      <td><button class="ghost" data-del="${i}" title="Remove">✕</button></td></tr>`).join("");
    $("reviewTable").querySelectorAll("input").forEach(inp => inp.oninput = () => {
      const r = rows[inp.dataset.i], f = inp.dataset.f, v = inp.value.trim().replace(",", ".");
      r[f] = f === "unit" ? v : (v === "" ? null : parseFloat(v));
    });
    $("reviewTable").querySelectorAll("[data-del]").forEach(b => b.onclick = () => { rows.splice(+b.dataset.del, 1); renderReview(); });
  }

  // ---------- step 3: results ----------
  const LABEL = { normal: "In range", mild: "Slightly out", notable: "Well out of range", critical: "Critical", unknown: "No range" };
  $("analyse").onclick = () => {
    const usable = rows.filter(r => Number.isFinite(r.value));
    if (!usable.length) { status("Add at least one test value first."); return; }
    show(E.analyse(usable));
  };

  function show(a) {
    const u = a.urgency;
    $("urgency").className = "urgency " + u.tone;
    $("urgency").innerHTML = `<h2>${u.tone === "critical" ? "🚨 " : u.tone === "normal" ? "✅ " : "🩺 "}${esc(u.label)}</h2><div>${esc(u.text)}</div>`;

    $("resTable").tBodies[0].innerHTML = a.results.map(r => {
      const range = r.low != null && r.high != null ? `${r.low} – ${r.high}` : r.high != null ? `< ${r.high}` : r.low != null ? `> ${r.low}` : "not printed";
      const dir = r.status === "high" ? " (high)" : r.status === "low" ? " (low)" : "";
      return `<tr><td><b>${esc(r.name)}</b><div class="mute">${esc(r.system)}</div></td>
        <td>${esc(r.value)} ${esc(r.unit)}</td><td>${esc(range)}${r.rangeSource === "typical" ? ' <span class="mute">(typical)</span>' : ""}</td>
        <td><span class="chip ${r.level}">${LABEL[r.level]}${esc(dir)}</span></td><td class="mute">Measures ${esc(r.measures)}.</td></tr>`;
    }).join("");

    $("firstDoc").textContent = a.doctors.first;
    $("refs").innerHTML = a.doctors.possibleReferrals.length
      ? `<p>They may refer you to:</p><ul>${a.doctors.possibleReferrals.map(s => `<li>${esc(s)}</li>`).join("")}</ul>`
      : `<p class="mute">No specialist is usually needed for these results.</p>`;
    $("refNote").textContent = a.doctors.note;
    $("qDoc").innerHTML = a.questions.doctor.map(q => `<li>${esc(q)}</li>`).join("") || "<li>What do these results mean for me?</li>";
    $("qPharm").innerHTML = a.questions.pharmacist.map(q => `<li>${esc(q)}</li>`).join("");

    $("results").classList.remove("hidden");
    renderCare();
    $("urgency").scrollIntoView({ behavior: "smooth" });
  }

  // ---------- care finder ----------
  function renderCare() {
    const p = place || ($("city").value.trim() ? { text: $("city").value.trim() } : null);
    $("line").innerHTML = "<b>Nurse line:</b> " + esc(E.HEALTH_LINES[$("region").value]) + ". <b>Emergencies:</b> 911 (or your local number).";
    $("care").innerHTML = E.careLinks(p).map(l => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a></li>`).join("");
  }
  $("findCare").onclick = () => { place = null; renderCare(); };
  $("region").onchange = renderCare;
  $("geo").onclick = () => {
    if (!navigator.geolocation) { $("line").textContent = "Location isn't available in this browser; type your city instead."; return; }
    navigator.geolocation.getCurrentPosition(
      pos => { place = { lat: +pos.coords.latitude.toFixed(3), lng: +pos.coords.longitude.toFixed(3) }; renderCare(); },
      () => { $("line").textContent = "Location permission was declined; type your city instead."; });
  };

  $("print").onclick = () => window.print();
  $("restart").onclick = () => { rows = []; place = null; $("results").classList.add("hidden"); $("reviewCard").classList.add("hidden"); $("paste").value = ""; status(""); window.scrollTo({ top: 0, behavior: "smooth" }); };
})();
