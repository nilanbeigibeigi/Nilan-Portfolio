(function () {
  'use strict';
  const E = window.ShieldEngine, D = window.ShieldData;
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const tms = (ts) => (typeof ts === 'number' ? ts : Date.parse(ts + 'Z'));
  const SEVLBL = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' };

  let events = D.build();
  let ctx = D.CONTEXT;
  let result = null, selected = null;
  const done = {}; // checklist state, in memory only

  // theme
  const root = document.documentElement;
  try { const t = localStorage.getItem('sd-theme'); if (t) root.dataset.theme = t; } catch (e) {}
  $('#theme').onclick = () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('sd-theme', root.dataset.theme); } catch (e) {}
    drawChart();
  };

  // tabs
  document.querySelectorAll('.tabs button').forEach((b) => (b.onclick = () => {
    document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('on', x === b));
    document.querySelectorAll('.panel').forEach((p) => p.classList.toggle('on', p.id === 'p-' + b.dataset.tab));
  }));

  function run() {
    result = E.analyze(events, ctx);
    selected = result.incidents[0] ? result.incidents[0].id : null;
    renderBrief(); renderList(); renderDetail(); renderLogs(); drawChart();
  }

  function renderBrief() {
    const c = ctx.company;
    $('#companyPill').textContent = `Demo company: ${c.name} (fictional) · ${c.staff} staff · ${c.city} · logs for Mon 7 – Sun 13 Dec 2026`;
    $('#briefText').textContent = result.briefing.text;
    $('#counts').innerHTML = ['critical', 'high', 'medium', 'low'].map((s) => `<div class="count ${s}"><b>${result.briefing.counts[s]}</b><span>${SEVLBL[s]}</span></div>`).join('');
    $('#doFirst').innerHTML = result.incidents.length ? '<b>First step for each incident</b>' : '<b>Nothing urgent.</b>';
    $('#nexts').innerHTML = result.incidents.slice(0, 5).map((i) => `<li><b>${esc(i.id)}</b> · ${esc((i.steps[0] || {}).text || 'Review')} <span class="mute">(${esc(SEVLBL[i.severity].toLowerCase())}${i.maybeBenign ? ', may be innocent' : ''})</span></li>`).join('');
    const users = new Set(events.map((e) => e.user || e.to).filter(Boolean));
    $('#stats').innerHTML = [
      [result.eventCount.toLocaleString('en-US'), 'log events read'],
      [result.alerts.length, 'alerts raised'],
      [result.incidents.length, 'incidents after grouping'],
      [result.reviewed.length, 'checked and dismissed as normal'],
    ].map(([n, l]) => `<div class="stat"><b>${n}</b><span>${l}</span></div>`).join('');
    $('#chartNote').textContent = `${users.size} accounts · events per hour · dots mark where each incident started`;
  }

  function drawChart() {
    const svg = $('#chart'); if (!svg || !result) return;
    const W = svg.clientWidth || 400, H = 110, pad = 14;
    const first = Math.min(...events.map((e) => tms(e.ts)));
    const start = Math.floor(first / 86400e3) * 86400e3, hours = 7 * 24;
    const bins = new Array(hours).fill(0);
    for (const e of events) { const h = Math.floor((tms(e.ts) - start) / 3600e3); if (h >= 0 && h < hours) bins[h]++; }
    const max = Math.max(...bins, 1), bw = (W - 2) / hours;
    const cs = getComputedStyle(root);
    const col = { critical: cs.getPropertyValue('--crit'), high: cs.getPropertyValue('--high'), medium: cs.getPropertyValue('--med'), low: cs.getPropertyValue('--low') };
    let s = '';
    bins.forEach((v, i) => { const h = Math.max(1, (v / max) * (H - pad * 2)); s += `<rect x="${1 + i * bw}" y="${H - pad - h}" width="${Math.max(bw - 0.6, 0.6)}" height="${h}" fill="var(--line)"></rect>`; });
    [0, 1, 2, 3, 4, 5, 6].map((k) => ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][new Date(start + k * 86400e3).getUTCDay()]).forEach((d, i) => { s += `<text x="${1 + i * 24 * bw + 2}" y="${H - 1}" font-size="10" fill="var(--mute)" font-family="Inter,sans-serif">${d}</text>`; });
    for (const inc of result.incidents) {
      const x = 1 + ((inc.start - start) / 3600e3) * bw;
      s += `<g><title>${esc(inc.id + ' · ' + inc.title)}</title><line x1="${x}" x2="${x}" y1="${pad - 4}" y2="${H - pad}" stroke="${col[inc.severity]}" stroke-width="1" stroke-dasharray="2 2"></line><circle cx="${x}" cy="${pad - 4}" r="4.5" fill="${col[inc.severity]}"></circle></g>`;
    }
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.innerHTML = s;
  }
  window.addEventListener('resize', () => drawChart());

  function renderList() {
    const el = $('#incList');
    if (!result.incidents.length) { el.innerHTML = '<div class="card">No incidents found in these logs.</div>'; return; }
    el.innerHTML = result.incidents.map((i) => `
      <button class="inc ${i.id === selected ? 'sel' : ''}" data-id="${i.id}">
        <div class="row"><span class="chip ${i.severity}">${SEVLBL[i.severity]}</span><span class="score">${i.id} · score ${i.score}</span>${i.maybeBenign ? '<span class="chip plain">may be innocent</span>' : ''}</div>
        <div class="t">${esc(i.title)}</div>
        <div class="mute">${esc(E.fmt(i.start))} · ${i.alerts.length} alert${i.alerts.length > 1 ? 's' : ''} · ${esc([...i.users, ...i.hosts].slice(0, 3).join(', '))}</div>
      </button>`).join('') + (result.reviewed.length ? `
      <div class="card reviewed"><h2 style="font-size:15px">Checked and not flagged</h2><ul style="padding-left:18px;margin:0">${result.reviewed.map((r) => `<li>${esc(r.what)}<br><span class="mute">${esc(r.why)}</span></li>`).join('')}</ul></div>` : '');
    el.querySelectorAll('.inc').forEach((b) => (b.onclick = () => {
      selected = b.dataset.id; renderList(); renderDetail();
      if (matchMedia('(max-width:860px)').matches) $('#incDetail').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }));
  }

  function renderDetail() {
    const el = $('#incDetail');
    const i = result.incidents.find((x) => x.id === selected);
    if (!i) { el.innerHTML = '<p class="mute">Select an incident.</p>'; return; }
    const people = [...i.users.map((u) => `👤 ${u}`), ...i.hosts.map((h) => `💻 ${h}`), ...i.ips.filter((x) => !(ctx.internalIps || []).includes(x)).map((x) => `🌐 ${x}`)];
    el.innerHTML = `
      <div class="row"><span class="chip ${i.severity}">${SEVLBL[i.severity]}</span><span class="score">${i.id} · risk score ${i.score}/100</span></div>
      <h2 style="font-size:20px;margin:8px 0 4px">${esc(i.title)}</h2>
      <div class="mute">${esc(E.fmt(i.start))} → ${esc(E.fmt(i.end))}</div>
      <div class="row" style="margin-top:8px">${people.map((p) => `<span class="chip plain">${esc(p)}</span>`).join('')}</div>
      ${i.maybeBenign ? '<div class="benign"><b>This may be innocent.</b> Ask the person first. If they can explain it, close the incident. If not, follow the steps below.</div>' : ''}
      <h3>Attack path</h3>
      <div class="stages">${E.STAGES.map((s) => `<span class="stage ${i.stages.includes(s) ? 'on' : ''}">${s}</span>`).join('')}</div>
      <h3>What happened</h3>
      <ol class="story">${i.story.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>
      <h3>Do this now</h3>
      <div class="steps">${i.steps.map((s, k) => { const key = i.id + ':' + k; return `<label class="${done[key] ? 'done' : ''}"><input type="checkbox" data-k="${key}" ${done[key] ? 'checked' : ''}/><span class="when ${s.when}">${s.when === 'now' ? 'Now' : s.when === 'check' ? 'Check' : 'This week'}</span><span class="txt">${esc(s.text)}</span></label>`; }).join('')}</div>
      <h3>Why ShieldDesk flagged it (${i.alerts.length} alert${i.alerts.length > 1 ? 's' : ''})</h3>
      ${i.alerts.map((a, k) => `
        <details class="alert" ${k === 0 ? 'open' : ''}>
          <summary>${esc(a.title)} <span class="score">· ${a.score} · ${esc(E.fmt(a.ts))}</span></summary>
          <ul>${a.evidence.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
          <div class="mitre">${a.mitre.map((m) => `<a href="https://attack.mitre.org/techniques/${m.id.replace('.', '/')}/" target="_blank" rel="noopener" title="${esc(m.name)}">${m.id} ${esc(m.name)}</a>`).join('')}</div>
        </details>`).join('')}
      <div class="row noprint" style="margin-top:12px">
        <button class="btn" id="copyRep">Copy report</button>
        <button class="btn ghost" id="dlRep">Download report (.md)</button>
        <button class="btn ghost" id="printRep">Print / PDF</button>
      </div>`;
    el.querySelectorAll('.steps input').forEach((c) => (c.onchange = () => { done[c.dataset.k] = c.checked; c.closest('label').classList.toggle('done', c.checked); }));
    $('#copyRep').onclick = async (ev) => { try { await navigator.clipboard.writeText(report(i)); ev.target.textContent = 'Copied ✓'; } catch (e) { ev.target.textContent = 'Copy blocked: use Download'; } };
    $('#dlRep').onclick = () => download(`${i.id}-report.md`, report(i), 'text/markdown');
    $('#printRep').onclick = () => window.print();
  }

  function report(i) {
    const L = [];
    L.push(`# ${i.id}: ${i.title}`, '', `**Severity:** ${SEVLBL[i.severity]} (${i.score}/100)  `, `**When:** ${E.fmt(i.start)} → ${E.fmt(i.end)}  `,
      `**Affected:** ${[...i.users, ...i.hosts, ...i.ips].join(', ')}  `, `**Attack path:** ${i.stages.join(' → ')}`, '');
    if (i.maybeBenign) L.push('> This may be innocent. Confirm with the person first.', '');
    L.push('## What happened', ...i.story.map((s, k) => `${k + 1}. ${s}`), '', '## Do this now', ...i.steps.map((s) => `- [ ] (${s.when}) ${s.text}`), '', '## Evidence');
    for (const a of i.alerts) { L.push(`### ${a.title} (${a.score})`, ...a.evidence.map((x) => `- ${x}`), `- ATT&CK: ${a.mitre.map((m) => `${m.id} ${m.name}`).join('; ')}`, ''); }
    L.push('_Generated by ShieldDesk (demo, synthetic data)._');
    return L.join('\n');
  }
  function download(name, text, type) {
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  // ---------- phish check ----------
  $('#phishSamples').innerHTML = Object.keys(D.SAMPLE_EMAILS).map((k) => `<button class="btn ghost" data-s="${esc(k)}">${esc(k)}</button>`).join('');
  $('#phishSamples').querySelectorAll('button').forEach((b) => (b.onclick = () => { $('#phishIn').value = D.SAMPLE_EMAILS[b.dataset.s]; checkPhish(); }));
  $('#phishGo').onclick = checkPhish;
  function checkPhish() {
    const raw = $('#phishIn').value.trim();
    if (!raw) { $('#phishOut').innerHTML = '<h2>Result</h2><p class="mute">Paste an email first.</p>'; return; }
    const em = E.parseRawEmail(raw), r = E.scoreEmail(em, ctx);
    const s = r.verdict === 'phishing' ? 'critical' : r.verdict === 'suspicious' ? 'medium' : 'low';
    const verdict = { phishing: "Phishing. Don't click, don't reply, report it.", suspicious: 'Suspicious. Check it by phone with the sender, using a number you already have.', ok: 'No strong warning signs.' }[r.verdict];
    const cs = getComputedStyle(root).getPropertyValue(s === 'critical' ? '--crit' : s === 'medium' ? '--med' : '--low');
    $('#phishOut').innerHTML = `<h2>Result</h2>
      <div class="gauge"><div class="num" style="color:${cs}">${r.score}</div><div style="flex:1"><div class="bar"><div style="width:${r.score}%;background:${cs}"></div></div><div class="mute" style="margin-top:4px">risk out of 100</div></div></div>
      <p><span class="chip ${s}">${r.verdict}</span> ${esc(verdict)}</p>
      <p class="mute">From <b>${esc(em.from || '(no From header)')}</b>${em.subject ? ` · "${esc(em.subject)}"` : ''}</p>
      <h3>Signals found</h3>
      ${r.reasons.length ? `<ul>${r.reasons.map((x) => `<li><b>+${x.pts}</b> ${esc(x.text)}${x.tech ? ` <span class="score">${x.tech.id}</span>` : ''}</li>`).join('')}</ul>` : '<p class="mute">None of the warning signs matched.</p>'}
      ${r.verdict === 'ok' ? '<p class="mute">A low score is not a guarantee. If an email asks for money, passwords or bank changes, always confirm by phone.</p>' : ''}`;
  }

  // ---------- raw logs ----------
  function describe(e) {
    switch (e.type) {
      case 'auth': return [`${e.user} · ${e.ip}`, `${e.result}${e.geo ? ' · ' + e.geo.city : ''}${e.reason ? ' · ' + e.reason : ''}`];
      case 'email': return [`→ ${e.to}`, `${e.from} · "${e.subject}"${(e.attachments || []).length ? ' · 📎 ' + e.attachments.join(', ') : ''}`];
      case 'url_click': return [e.user, e.url];
      case 'mailbox_rule': return [`${e.user} · ${e.ip || ''}`, `rule "${e.rule_name}" · ${e.conditions} · ${e.actions}${e.forward_to ? ' → ' + e.forward_to : ''}`];
      case 'process': return [`${e.user} · ${e.host}`, `${e.parent} → ${e.process} ${e.cmdline || ''}`];
      case 'dns': return [e.host, e.query];
      case 'net': return [`${e.user || ''} · ${e.host}`, `${E.fmtBytes(e.bytes_out)} → ${e.dest} (${e.category})`];
      default: return [e.user || e.host || '', JSON.stringify(e)];
    }
  }
  function renderLogs() {
    const type = $('#logType').value, q = $('#logQ').value.trim().toLowerCase();
    const rows = events.filter((e) => (!type || e.type === type) && (!q || JSON.stringify(e).toLowerCase().includes(q)));
    $('#logCount').textContent = `${rows.length.toLocaleString('en-US')} of ${events.length.toLocaleString('en-US')} events${rows.length > 400 ? ' · showing the first 400' : ''}`;
    $('#logTable tbody').innerHTML = rows.slice(0, 400).map((e) => { const [w, d] = describe(e); return `<tr><td class="mono">${esc(E.fmt(tms(e.ts)))}</td><td><span class="chip plain">${esc(e.type)}</span></td><td>${esc(w)}</td><td style="word-break:break-word">${esc(d)}</td></tr>`; }).join('');
  }
  $('#logType').onchange = renderLogs;
  let qt; $('#logQ').oninput = () => { clearTimeout(qt); qt = setTimeout(renderLogs, 150); };
  $('#dl').onclick = () => download('harbourline-week-logs.json', JSON.stringify(events, null, 1), 'application/json');
  $('#up').onchange = async (ev) => {
    const f = ev.target.files[0]; if (!f) return;
    try {
      const data = JSON.parse(await f.text());
      if (!Array.isArray(data) || !data.every((x) => x && x.type && x.ts)) throw new Error('Expected a JSON array of events, each with "type" and "ts".');
      events = data.sort((a, b) => (a.ts < b.ts ? -1 : 1));
      run();
      $('#logCount').textContent += ` · loaded ${f.name}`;
    } catch (e) { alert('Could not load that file: ' + e.message); }
  };

  run();
})();
