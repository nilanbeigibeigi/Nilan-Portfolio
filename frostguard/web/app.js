(async function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const root = document.documentElement;
  try { const t = localStorage.getItem('fg-theme'); if (t) root.dataset.theme = t; } catch (e) {}
  $('#theme').onclick = () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('fg-theme', root.dataset.theme); } catch (e) {}
    drawHistory();
  };
  document.querySelectorAll('.tabs button').forEach((b) => (b.onclick = () => {
    document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('on', x === b));
    document.querySelectorAll('.panel').forEach((p) => p.classList.toggle('on', p.id === 'p-' + b.dataset.tab));
    if (b.dataset.tab === 'predict') drawHistory();
  }));
  const css = (v) => getComputedStyle(root).getPropertyValue(v).trim();
  const [hist, metrics] = await Promise.all(['web/history.json', 'web/predict_metrics.json'].map((f) => fetch(f).then((r) => r.json())));
  $('#sitePill').textContent = hist.site.name;

  // ---------- fleet: twin + detector per unit ----------
  const DT = 30, KEEP = 12 * 3600 / DT;
  const units = hist.site.units.map(([name, kind], k) => {
    const u = new FGTwin.Unit(name, kind, 7000 + k);
    return { name, kind, twin: u, det: new FGDetect.UnitDetector(name, u.limit, u.setpoint, u.hyst, u.freezer), buf: [], last: null, log: {} };
  });
  let t = 0, sel = 0, playing = true, speed = 300, carry = 0;
  const events = [];

  function stepAll(record) {
    for (const u of units) {
      const r = u.twin.step(t, DT);
      const ev = u.det.update(t, r.temp, r.door, r.current, r.ambient, r.power);
      u.last = r;
      u.buf.push([t, r.temp, r.comp, r.door, u.twin.limit]);
      if (u.buf.length > KEEP) u.buf.shift();
      // food-safety log, per simulated day
      const day = Math.floor(t / 86400), h = (t % 86400) / 3600;
      const L = (u.log[day] = u.log[day] || { min: 1e9, max: -1e9, above: 0, am: null, pm: null, ev: [] });
      L.min = Math.min(L.min, r.temp); L.max = Math.max(L.max, r.temp);
      if (r.temp > u.twin.limit) L.above += DT / 60;
      if (L.am === null && h >= 8) L.am = r.temp;
      if (L.pm === null && h >= 16) L.pm = r.temp;
      if (record) for (const e of ev) { if (e.level !== 'info' || ['POWER_RESTORED', 'TEMP_OK', 'DOOR_CLOSED'].includes(e.type)) { events.unshift(Object.assign({ name: u.name }, e)); if (e.level !== 'info') L.ev.push(clock(e.t) + ' ' + e.msg); } }
    }
    t += DT;
  }
  // commissioning: 4 quiet days so each unit learns its running current and thermal time constant
  while (t < 4 * 86400 - 6 * 3600) stepAll(false);
  for (const u of units) u.log = {};

  function clock(ts) { const d = Math.floor(ts / 86400), h = Math.floor((ts % 86400) / 3600), m = Math.floor((ts % 3600) / 60); return `Day ${d} · ${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`; }

  // ---------- controls ----------
  const SPEEDS = [[1, 'Real time'], [60, '1 min/s'], [300, '5 min/s'], [1800, '30 min/s'], [3600, '1 h/s']];
  $('#speed').innerHTML = SPEEDS.map(([s, l]) => `<button data-s="${s}">${l}</button>`).join('');
  const syncSpeed = () => { $('#speed').querySelectorAll('button').forEach((b) => b.classList.toggle('on', +b.dataset.s === speed)); $('#speedNote').textContent = speed === 1 ? 'one reading every 30 s, like the real device' : ''; };
  $('#speed').querySelectorAll('button').forEach((b) => (b.onclick = () => { speed = +b.dataset.s; syncSpeed(); })); syncSpeed();
  $('#play').onclick = () => { playing = !playing; $('#play').textContent = playing ? '⏸ Pause' : '▶ Play'; };
  $('#injUnit').innerHTML = units.map((u, k) => `<option value="${k}">${esc(u.name)}</option>`).join('');
  $('#inject').onclick = () => {
    const k = +$('#injUnit').value, tw = units[k].twin, f = $('#injFault').value;
    if (f === 'door') tw.addFault('door_ajar', t, { duration: 3600 });
    if (f === 'power') tw.addFault('power_outage', t, { duration: 3 * 3600 });
    if (f === 'comp') tw.addFault('compressor_failure', t, { precursorDays: 0.3 });
    if (f === 'leak') tw.addFault('refrigerant_leak', t, { days: 2 });
    if (f === 'drift') tw.addFault('sensor_drift', t, { rate: 6 });
    sel = k;
    if (speed < 300) { speed = 300; syncSpeed(); }
  };
  $('#clear').onclick = () => units.forEach((u) => u.twin.clearFaults());

  // ---------- rendering ----------
  function status(u) {
    const d = u.det;
    if (d.excLevel >= 2 || (d.notCoolingT > t - 6 * 3600) || d.flags.no_comp) return 'crit';
    if (d.excLevel === 1 || d.doorAlerted || d.ttdLast !== null || d.flags.short_cycle || d.flags.suspect || d.mainsDownSince !== null) return 'warn';
    return 'ok';
  }
  const LBL = { ok: 'OK', warn: 'Warning', crit: 'Critical' };
  function renderFleet() {
    $('#fleet').innerHTML = units.map((u, k) => {
      const r = u.last, s = status(u), d = u.det;
      const notes = [];
      if (!r.power) notes.push('⚡ on battery');
      if (r.door) notes.push('🚪 open');
      if (d.ttdLast !== null) notes.push(`⏱ ${Math.round(d.ttdLast)} min to ${u.twin.limit}°C`);
      if (d.excLevel) notes.push(`${Math.round(d.aboveS / 60)} min above limit`);
      return `<div class="unit ${s} ${k === sel ? 'sel' : ''}" data-k="${k}">
        <div class="row"><span class="name">${esc(u.name)}</span><span class="chip c-${s}">${LBL[s]}</span></div>
        <div class="row"><span class="temp">${r.temp.toFixed(1)}°</span><span class="small">set ${u.twin.setpoint}° · limit ${u.twin.limit}°</span></div>
        <div class="row small"><span>${r.comp ? '❄ compressor ' + r.current.toFixed(1) + ' A' : 'compressor off'}</span><span>${esc(notes.join(' · '))}</span></div>
        <canvas data-c="${k}"></canvas></div>`;
    }).join('');
    document.querySelectorAll('.unit').forEach((el) => (el.onclick = () => { sel = +el.dataset.k; }));
    units.forEach((u, k) => spark(document.querySelector(`canvas[data-c="${k}"]`), u));
  }
  function spark(cv, u) {
    const W = cv.clientWidth || 260, H = 46, dpr = window.devicePixelRatio || 1;
    cv.width = W * dpr; cv.height = H * dpr; const c = cv.getContext('2d'); c.scale(dpr, dpr);
    const b = u.buf.slice(-360); if (b.length < 2) return;
    const lim = u.twin.limit, ys = b.map((x) => x[1]);
    const lo = Math.min(...ys, u.twin.setpoint - 2), hi = Math.max(...ys, lim + 1);
    const y = (v) => H - 3 - ((v - lo) / (hi - lo)) * (H - 6);
    c.strokeStyle = css('--crit'); c.setLineDash([3, 3]); c.beginPath(); c.moveTo(0, y(lim)); c.lineTo(W, y(lim)); c.stroke(); c.setLineDash([]);
    c.strokeStyle = css('--cold'); c.lineWidth = 1.5; c.beginPath();
    b.forEach((x, i) => { const px = (i / (b.length - 1)) * W; i ? c.lineTo(px, y(x[1])) : c.moveTo(px, y(x[1])); }); c.stroke();
  }
  function drawDetail() {
    const u = units[sel], cv = $('#detail'), W = cv.clientWidth || 600, H = 240, dpr = window.devicePixelRatio || 1;
    cv.width = W * dpr; cv.height = H * dpr; const c = cv.getContext('2d'); c.scale(dpr, dpr);
    const b = u.buf; if (b.length < 2) return;
    const padL = 36, padB = 18, lim = u.twin.limit;
    const ys = b.map((x) => x[1]); const lo = Math.min(...ys, u.twin.setpoint - 2) - 0.5, hi = Math.max(...ys, lim + 1.5) + 0.5;
    const x = (i) => padL + (i / (KEEP - 1)) * (W - padL - 4), y = (v) => (H - padB) - ((v - lo) / (hi - lo)) * (H - padB - 6);
    const off = KEEP - b.length;
    c.fillStyle = css('--accbg');
    b.forEach((p, i) => { if (p[2]) c.fillRect(x(i + off), 0, Math.max(1, (W - padL) / KEEP + 0.5), H - padB); });
    c.fillStyle = css('--warn');
    b.forEach((p, i) => { if (p[3]) c.fillRect(x(i + off), H - padB - 6, 1.5, 6); });
    c.strokeStyle = css('--line'); c.fillStyle = css('--mute'); c.font = '11px Inter, sans-serif';
    for (let k = 0; k <= 4; k++) { const v = lo + (k / 4) * (hi - lo); c.beginPath(); c.moveTo(padL, y(v)); c.lineTo(W, y(v)); c.stroke(); c.fillText(v.toFixed(0) + '°', 4, y(v) + 4); }
    for (let k = 0; k <= 4; k++) c.fillText(`-${12 - k * 3}h`, x((k / 4) * (KEEP - 1)) - 10, H - 4);
    c.strokeStyle = css('--crit'); c.setLineDash([5, 4]); c.beginPath(); c.moveTo(padL, y(lim)); c.lineTo(W, y(lim)); c.stroke(); c.setLineDash([]);
    c.strokeStyle = css('--cold'); c.lineWidth = 1.8; c.beginPath();
    b.forEach((p, i) => (i ? c.lineTo(x(i + off), y(p[1])) : c.moveTo(x(i + off), y(p[1])))); c.stroke();
    $('#detTitle').textContent = u.name;
    const d = u.det;
    $('#detInfo').textContent = `learned: τ ${d.tau ? Math.round(d.tau) + ' min' : '…'} · running current ${d.iOn ? d.iOn.toFixed(1) + ' A' : '…'}`;
  }
  const LC = { warn: ['--warn', '--warnbg'], critical: ['--crit', '--critbg'], discard: ['--crit', '--critbg'], info: ['--ok', '--okbg'] };
  let shownEv = -1;
  function renderFeed() {
    if (events.length === shownEv) return;
    shownEv = events.length;
    if (!events.length) return;
    $('#feed').innerHTML = events.slice(0, 40).map((e) => `<div class="ev" style="--c:var(${LC[e.level][0]});--bgc:var(${LC[e.level][1]})"><b>${esc(clock(e.t))} · ${esc(e.name)} · ${esc(e.level.toUpperCase())}</b><br>${esc(e.msg)}</div>`).join('');
  }
  function renderLog() {
    const rows = [];
    units.forEach((u) => Object.entries(u.log).forEach(([day, L]) => rows.push({ day: +day, unit: u.name, limit: u.twin.limit, ...L })));
    rows.sort((a, b) => b.day - a.day || a.unit.localeCompare(b.unit));
    $('#logTable').innerHTML = '<tr><th>Day</th><th>Unit</th><th class="num">08:00</th><th class="num">16:00</th><th class="num">Min</th><th class="num">Max</th><th class="num">Min above</th><th>Status</th><th>Events</th><th>Corrective action</th></tr>' +
      rows.slice(0, 24).map((r) => { const ok = !r.ev.length && r.above < 30; return `<tr><td>${r.day}</td><td>${esc(r.unit)}</td><td class="num">${r.am === null ? '–' : r.am.toFixed(1)}</td><td class="num">${r.pm === null ? '–' : r.pm.toFixed(1)}</td><td class="num">${r.min.toFixed(1)}</td><td class="num">${r.max.toFixed(1)}</td><td class="num">${Math.round(r.above)}</td><td><span class="chip ${ok ? 'c-ok' : 'c-crit'}">${ok ? 'OK' : 'Action'}</span></td><td class="small" style="font-family:inherit">${esc(r.ev.slice(0, 3).join(' | '))}</td><td class="mute">${ok ? '' : '__________'}</td></tr>`; }).join('');
    return rows;
  }
  $('#dlLog').onclick = () => {
    const rows = renderLog();
    const head = 'day,unit,limit_c,check_08_00,check_16_00,min_c,max_c,minutes_above_limit,status,events,corrective_action,checked_by';
    const q = (s) => '"' + String(s).replace(/"/g, '""') + '"';
    const csv = [head, ...rows.map((r) => [r.day, q(r.unit), r.limit, r.am === null ? '' : r.am.toFixed(1), r.pm === null ? '' : r.pm.toFixed(1), r.min.toFixed(1), r.max.toFixed(1), Math.round(r.above), (!r.ev.length && r.above < 30) ? 'OK' : 'ACTION NEEDED', q(r.ev.join(' | ')), '', ''].join(','))].join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); a.download = 'frostguard-temperature-log.csv'; a.click();
  };

  // ---------- predictive history (precomputed by the Python models) ----------
  const COLORS = ['#0b7fb3', '#2f7a3e', '#c0262d', '#9a6700', '#6b4bd6', '#7d8b93'];
  function drawHistory() {
    const cv = $('#hist'); if (!cv.clientWidth) return;
    const W = cv.clientWidth, H = 300, dpr = window.devicePixelRatio || 1;
    cv.width = W * dpr; cv.height = H * dpr; const c = cv.getContext('2d'); c.scale(dpr, dpr);
    const days = hist.days.filter((d) => d.cloud_p), thr = hist.thresholds.cloud, padL = 40, padB = 22;
    const x = (d) => padL + ((d - 5) / 24) * (W - padL - 8), y = (p) => (H - padB) - p * (H - padB - 8);
    c.strokeStyle = css('--line'); c.fillStyle = css('--mute'); c.font = '11px Inter, sans-serif';
    for (const p of [0, 0.25, 0.5, 0.75, 1]) { c.beginPath(); c.moveTo(padL, y(p)); c.lineTo(W, y(p)); c.stroke(); c.fillText(Math.round(p * 100) + '%', 4, y(p) + 4); }
    for (let d = 5; d <= 29; d += 4) c.fillText('day ' + d, Math.min(x(d) - 14, W - 44), H - 5);
    c.strokeStyle = css('--crit'); c.setLineDash([5, 4]); c.beginPath(); c.moveTo(padL, y(thr)); c.lineTo(W, y(thr)); c.stroke(); c.setLineDash([]);
    c.fillStyle = css('--crit'); c.fillText('alert threshold', W - 90, y(thr) - 4);
    hist.site.units.forEach((_, u) => {
      c.strokeStyle = COLORS[u]; c.lineWidth = 2; c.beginPath();
      days.forEach((d, i) => (i ? c.lineTo(x(d.day), y(d.cloud_p[u])) : c.moveTo(x(d.day), y(d.cloud_p[u])))); c.stroke();
    });
    $('#histLegend').innerHTML = hist.site.units.map(([n], u) => `<span style="color:${COLORS[u]}">●</span> ${esc(n)}`).join(' &nbsp; ');
  }
  {
    const thr = hist.thresholds.cloud, names = hist.site.units.map((x) => x[0]);
    const first = {};
    hist.days.forEach((d) => d.cloud_p && d.cloud_p.forEach((p, u) => { if (p >= thr && first[u] === undefined) first[u] = d.day; }));
    $('#histNote').textContent = 'Every night the cloud model scores each unit from its daily behaviour: how long the compressor runs at night (no door traffic), current draw, cycle length and short-cycling, compared with the unit\'s own first week. Here is what it said over 30 days.';
    const truth = hist.faults;
    $('#histTable').innerHTML = '<tr><th>Unit</th><th>What really happened (hidden from the model)</th><th>First health alert</th><th>Verdict</th></tr>' + names.map((n, u) => {
      const f = truth[n] || 'nothing (healthy)';
      const a = first[u];
      let v = '';
      if (n.startsWith('Reach-in #2')) v = a !== undefined ? `<span class="chip c-ok">caught</span> ${a - 9} day(s) after the coils started fouling, long before any food was at risk` : 'missed';
      else if (n === 'Walk-in freezer') v = a !== undefined ? `<span class="chip c-ok">caught</span> about ${26 - a} days before the compressor died` : 'missed';
      else if (a !== undefined) v = `<span class="chip c-warn">false alarm</span> on day ${a}. It happens: about 1 per unit every 4 months`;
      else v = f.includes('door') || f.includes('power') ? '<span class="chip c-ok">correctly ignored</span>: not an equipment fault (the real-time alerts handled it)' : '<span class="chip c-ok">no alert</span>';
      return `<tr><td>${esc(n)}</td><td>${esc(f)}</td><td class="num">${a === undefined ? '–' : 'day ' + a}</td><td>${v}</td></tr>`;
    }).join('');
  }

  // ---------- results tab ----------
  {
    const m = metrics, row = (k, label) => { const r = m[k], t = r.test_fleet; return `<tr><td><b>${label}</b></td><td class="num">${t.caught}/${t.failures} (${Math.round(t.catch_rate * 100)}%)</td><td class="num">${t.median_lead_days} days</td><td class="num">${t.false_alarms_per_unit_month}</td><td class="small" style="font-family:inherit">${esc(Object.entries(r.test_caught_by_fault).map(([a, b]) => a.replace(/_/g, ' ') + ' ' + b).join(' · '))}</td></tr>`; };
    $('#results').innerHTML = `<h2>Predicting equipment failure a week ahead</h2>
      <p class="mute">Trained on 400 simulated units over 50 days, tested on a <b>different</b> fleet of 250 units it never saw. "Caught" means at least one alert in the 7 days before the unit lost temperature.</p>
      <div class="tablewrap"><table><tr><th>Model</th><th class="num">Failures caught</th><th class="num">Median warning</th><th class="num">False alarms / unit / month</th><th>By fault type</th></tr>
      ${row('cloud_gbm', 'Cloud model (gradient boosting, 17 features)')}${row('edge_logistic', 'On-chip model (6 weights, runs on the ESP32)')}${row('rule_night_duty_+30pct', 'Technician rule: "night run-time +30%"')}</table></div>
      <h3>Real-time alerts</h3>
      <div class="tablewrap"><table>
        <tr><td>False alarms on 100 healthy units over 14 days</td><td class="num">0.13 per unit per month, all "warn" level, never critical</td></tr>
        <tr><td>Time-to-danger forecast (power cuts at different hours, 5 unit types)</td><td class="num">median error 1 min; 90%+ within 5 min or 25%</td></tr>
        <tr><td>Learned thermal time constant vs the true physics</td><td class="num">within 15% for every unit</td></tr>
        <tr><td>Compressor short-cycling warning before it fails</td><td class="num">6+ hours before temperature is lost</td></tr>
        <tr><td>Browser detector vs device firmware detector</td><td class="num">identical events on the recorded test trace</td></tr>
      </table></div>
      <h3>Honest limits</h3>
      <p>All of this is simulated: a lumped thermal model is simpler than a real fridge (defrost cycles, multiple evaporators, product load). Real thresholds need a few weeks of real data per site. The cloud model's false-alarm rate (about one every four months per unit) is acceptable for a maintenance hint, not for an alarm, which is why safety alarms come from the real-time rules, not the model.</p>`;
  }

  // ---------- loop ----------
  setInterval(() => {
    if (playing) {
      carry += (speed * 0.1) / DT;
      let n = Math.floor(carry); carry -= n;
      n = Math.min(n, 400);
      while (n-- > 0) stepAll(true);
    }
    $('#clock').textContent = clock(t);
    renderFleet(); drawDetail(); renderFeed();
  }, 100);
  setInterval(renderLog, 1000);
  renderLog(); drawHistory();
  window.addEventListener('resize', drawHistory);
})();
