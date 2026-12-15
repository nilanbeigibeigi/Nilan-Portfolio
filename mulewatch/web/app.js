(async function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = (n) => (n < 0 ? '−$' : '$') + Math.abs(Math.round(n)).toLocaleString('en-US');
  const pct = (x, d = 0) => (x * 100).toFixed(d) + '%';
  const root = document.documentElement;
  try { const t = localStorage.getItem('mw-theme'); if (t) root.dataset.theme = t; } catch (e) {}
  $('#theme').onclick = () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('mw-theme', root.dataset.theme); } catch (e) {}
  };
  document.querySelectorAll('.tabs button').forEach((b) => (b.onclick = () => {
    document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('on', x === b));
    document.querySelectorAll('.panel').forEach((p) => p.classList.toggle('on', p.id === 'p-' + b.dataset.tab));
  }));

  const [stream, trees, spec, metrics, rings, drift] = await Promise.all(
    ['stream.json', 'trees.json', 'model_spec.json', 'metrics.json', 'rings.json', 'drift_summary.json'].map((f) => fetch('web/' + f).then((r) => (r.ok ? r.json() : null))));
  const FEATURES = trees.features;

  // ---------- engine 2: JavaScript tree walker (also gives reason codes) ----------
  function walk(tree, x) {
    let n = tree[0];
    while (n.length > 1) { const v = x[n[0]]; n = tree[(v == null ? n[5] : v <= n[1]) ? n[2] : n[3]]; }
    return n[0];
  }
  const jsPredict = (x) => 1 / (1 + Math.exp(-trees.trees.reduce((s, t) => s + walk(t, x), 0)));
  function contributions(x) {
    const c = new Array(FEATURES.length).fill(0);
    for (const t of trees.trees) {
      let n = t[0];
      while (n.length > 1) {
        const v = x[n[0]], next = t[(v == null ? n[5] : v <= n[1]) ? n[2] : n[3]];
        c[n[0]] += (next.length > 1 ? next[4] : next[0]) - n[4];
        n = next;
      }
    }
    return c;
  }
  const reasons = (x) => { const c = contributions(x); return c.map((v, i) => [v, i]).sort((a, b) => b[0] - a[0]).slice(0, 3).filter((p) => p[0] > 0.05).map((p) => spec.reasons[FEATURES[p[1]]]); };

  // ---------- engine 1: ONNX Runtime Web ----------
  let session = null, outName = null, engine = 'JavaScript trees';
  try {
    ort.env.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/';
    ort.env.wasm.numThreads = 1;
    session = await ort.InferenceSession.create('web/model.onnx', { executionProviders: ['wasm'] });
    outName = session.outputNames.find((n) => /prob/i.test(n)) || session.outputNames[1];
    engine = 'ONNX Runtime Web (WebAssembly)';
  } catch (e) { console.warn('ONNX unavailable, using JS trees', e); session = null; }
  async function scoreBatch(xs) {
    if (!session) return xs.map(jsPredict);
    const flat = new Float32Array(xs.length * FEATURES.length);
    xs.forEach((x, i) => flat.set(x, i * FEATURES.length));
    const out = await session.run({ features: new ort.Tensor('float32', flat, [xs.length, FEATURES.length]) }, [outName]);
    const p = out[outName].data;
    return xs.map((_, i) => p[i * 2 + 1]);
  }
  const ep = $('#engPill'); ep.className = 'pill ' + (session ? 'ok' : 'bad'); ep.innerHTML = `<i></i>Model running on: ${engine}`;

  // cross-check the two engines on 600 payments
  {
    const xs = stream.slice(0, 600).map((r) => r.x);
    const a = await scoreBatch(xs), b = xs.map(jsPredict);
    let maxd = 0, agree = 0;
    const tf0 = spec.thresholds.friction, th0 = spec.thresholds.hold;
    const dec = (p) => (p >= th0 ? 2 : p >= tf0 ? 1 : 0);
    a.forEach((p, i) => { maxd = Math.max(maxd, Math.abs(p - b[i])); if (dec(p) === dec(b[i])) agree++; });
    const ap = $('#agreePill'); ap.className = 'pill ' + (agree === xs.length ? 'ok' : 'bad');
    ap.innerHTML = `<i></i>${session ? 'ONNX vs JS engine' : 'JS engine self-check'}: ${agree}/${xs.length} same decisions · max diff ${maxd.toExponential(1)}`;
  }

  // ---------- state ----------
  let tf = spec.thresholds.friction, th = spec.thresholds.hold;
  $('#tf').value = tf; $('#th').value = th;
  const C = spec.costs;
  let i = 0, playing = false, timer = null, st;
  function resetState() {
    st = { n: 0, hold: 0, fric: 0, fraudN: 0, caught: 0, stopped: 0, lost: 0, fa: 0, ms: 0, faCost: 0 };
    i = 0; $('#feed').innerHTML = ''; victims.clear(); drawGraph(true); renderKpis();
  }
  function decide(p) { return p >= th ? 'hold' : p >= tf ? 'friction' : 'allow'; }
  const isFraud = (r) => r.truth !== 'legit';
  const dayLabel = (ts) => { const d = Math.floor(ts / 86400), h = Math.floor((ts % 86400) / 3600), m = Math.floor((ts % 3600) / 60); return `D${d} ${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`; };
  const TRUTH = { legit: 'Real payment', mule_passthrough: 'Mule passing money on', account_takeover: 'Account takeover (SIM swap)', scam_investment: 'Investment scam victim', scam_romance: 'Romance scam victim', scam_impersonation: 'Impersonation scam victim', scam_invoice: 'Fake-invoice scam victim' };

  function renderKpis() {
    const avg = st.n ? st.ms / st.n : 0;
    const k = [
      [st.n.toLocaleString('en-US'), 'payments scored', ''],
      [`${st.hold} / ${st.fric}`, 'held / friction', ''],
      [`${st.caught}/${st.fraudN}`, 'frauds caught (truth)', st.fraudN && st.caught / st.fraudN > 0.8 ? 'good' : ''],
      [money(st.stopped), 'scam money stopped (expected)', 'good'],
      [money(st.lost), 'scam money lost', st.lost ? 'bad' : ''],
      [`${st.fa} · ${avg.toFixed(3)} ms`, 'false alarms · avg score time', ''],
    ];
    $('#kpis').innerHTML = k.map(([b, s, c]) => `<div class="kpi ${c}"><b>${b}</b><span>${s}</span></div>`).join('');
    $('#streamNote').textContent = `Replaying the held-out test week (days 43–49): ${stream.length.toLocaleString('en-US')} payments, ${stream.filter(isFraud).length} of them fraud. The model never saw these during training. Position: ${i.toLocaleString('en-US')} / ${stream.length.toLocaleString('en-US')}.`;
  }

  function addFeed(r, p, d, rs) {
    const fraud = isFraud(r), showT = $('#truth').checked;
    let t = '';
    if (showT) {
      if (fraud && d !== 'allow') t = `<span class="truth t-ok">✓ caught: ${esc(TRUTH[r.truth])}</span>`;
      else if (fraud) t = `<span class="truth t-miss">✗ missed: ${esc(TRUTH[r.truth])}</span>`;
      else if (d !== 'allow') t = `<span class="truth t-fa">false alarm: real payment</span>`;
    }
    const div = document.createElement('div');
    div.className = 'tx ' + d;
    div.innerHTML = `<span class="mono mute" style="font-family:var(--mono);font-size:12px">${dayLabel(r.ts)}</span>
      <span class="who" title="${esc(r.from)} → ${esc(r.to)}">${esc(r.from)} → ${esc(r.to)}</span>
      <span class="amt">${money(r.amt)}<div class="bar" title="fraud probability ${(p * 100).toFixed(1)}%"><i style="width:${Math.min(100, Math.sqrt(p) * 100)}%"></i></div></span>
      <span class="chip c-${d}">${d}</span>
      ${(rs.length || t) ? `<div class="why">${t}${t && rs.length ? ' · ' : ''}${esc(rs.join(' · '))}</div>` : ''}`;
    const feed = $('#feed'); feed.prepend(div);
    while (feed.children.length > 40) feed.lastChild.remove();
    if (d === 'friction') $('#fricAmt').textContent = Math.round(r.amt).toLocaleString('en-US');
  }

  async function tick() {
    const per = Math.max(1, Math.round(+$('#speed').value / 10));
    const batch = stream.slice(i, i + per);
    if (!batch.length) { stop(); $('#play').textContent = '✓ Week finished · Reset to replay'; return; }
    const t0 = performance.now();
    const ps = await scoreBatch(batch.map((r) => r.x));
    st.ms += performance.now() - t0;
    batch.forEach((r, k) => {
      const p = ps[k], d = decide(p), fraud = isFraud(r);
      st.n++;
      if (d === 'hold') st.hold++; if (d === 'friction') st.fric++;
      if (fraud) {
        st.fraudN++;
        if (d !== 'allow') st.caught++;
        const stopRate = d === 'hold' ? C.hold_stop : d === 'friction' ? C.friction_stop : 0;
        st.stopped += r.amt * stopRate; st.lost += r.amt * (1 - stopRate);
      } else if (d !== 'allow') st.fa++;
      const show = d !== 'allow' || fraud || Math.random() < 0.12;
      if (show) addFeed(r, p, d, d !== 'allow' ? reasons(r.x) : []);
      if (ringCore.has(r.to) && !ringCore.has(r.from) && !r.from.startsWith('EXT')) addVictim(r.from, r.to, d);
    });
    i += batch.length;
    renderKpis();
  }
  function start() { playing = true; $('#play').textContent = '⏸ Pause'; timer = setInterval(tick, 100); }
  function stop() { playing = false; clearInterval(timer); $('#play').textContent = '▶ Resume'; }
  $('#play').onclick = () => (playing ? stop() : (i >= stream.length ? (resetState(), start()) : start()));
  $('#reset').onclick = () => { stop(); $('#play').textContent = '▶ Start the stream'; resetState(); };
  const syncT = () => { tf = +$('#tf').value; th = Math.max(+$('#th').value, tf); $('#vTf').textContent = tf.toFixed(3); $('#vTh').textContent = th.toFixed(2); };
  $('#tf').oninput = $('#th').oninput = syncT; syncT();
  $('#speed').oninput = () => ($('#vSpeed').textContent = $('#speed').value + '/s'); $('#speed').oninput();

  // ---------- ring graph (d3 force layout) ----------
  const ringCore = new Set(rings.rings.flatMap((r) => r.core));
  const victims = new Map();
  let sim = null, gNodes = [], gLinks = [];
  function baseGraph() {
    const nodes = new Map();
    rings.rings.forEach((r, k) => {
      r.core.forEach((m) => nodes.set(m, { id: m, type: 'mule', ring: k, score: rings.scores[m] || 0 }));
      (r.cashout || []).forEach((x) => nodes.set(x, { id: x, type: 'cash', ring: k }));
    });
    const agg = new Map();
    for (const [s, r, a] of rings.edges) {
      if (!nodes.has(s) || !nodes.has(r)) continue;
      const key = s < r ? s + '|' + r : r + '|' + s;
      agg.set(key, (agg.get(key) || 0) + a);
    }
    const links = [...agg].map(([k, a]) => { const [s, t] = k.split('|'); return { source: s, target: t, w: a }; });
    return { nodes: [...nodes.values()], links };
  }
  function addVictim(v, mule, d) {
    if (victims.has(v) || victims.size >= 70) return;
    victims.set(v, { id: v, type: 'victim', d });
    gNodes.push(victims.get(v));
    gLinks.push({ source: v, target: mule, w: 1, live: true });
    drawGraph(false);
  }
  function drawGraph(full) {
    const svg = d3.select('#graph');
    const W = svg.node().clientWidth || 500, H = 420;
    if (full) {
      const b = baseGraph(); gNodes = b.nodes; gLinks = b.links;
      svg.selectAll('*').remove();
      svg.append('g').attr('class', 'links'); svg.append('g').attr('class', 'nodes');
      if (sim) sim.stop();
      sim = d3.forceSimulation().force('charge', d3.forceManyBody().strength(-38)).force('center', d3.forceCenter(W / 2, H / 2))
        .force('x', d3.forceX(W / 2).strength(0.06)).force('y', d3.forceY(H / 2).strength(0.08))
        .force('link', d3.forceLink().id((d) => d.id).distance((l) => (l.live ? 22 : 30)));
      $('#ringNote').textContent = `${rings.rings.length} rings found in the test week from money-flow shape alone (no labels): ${ringCore.size} mule accounts, ${money(rings.rings.reduce((s, r) => s + r.inflow, 0))} passed through. Yellow dots appear as victims pay in during the stream.`;
    }
    const colors = { mule: '#c0262d', cash: getComputedStyle(root).getPropertyValue('--ink').trim() || '#3a3f52', victim: '#d9a400' };
    const link = svg.select('.links').selectAll('line').data(gLinks, (d) => (d.source.id || d.source) + '-' + (d.target.id || d.target));
    link.enter().append('line').attr('stroke', (d) => (d.live ? '#d9a400' : 'currentColor')).attr('stroke-opacity', (d) => (d.live ? 0.7 : 0.28))
      .attr('stroke-width', (d) => (d.live ? 1.2 : Math.min(4, 0.6 + Math.log10(d.w + 1) / 1.5))).style('color', 'var(--mute)');
    const node = svg.select('.nodes').selectAll('circle').data(gNodes, (d) => d.id);
    node.enter().append('circle').attr('r', (d) => (d.type === 'mule' ? 4 + 4 * (d.score || 0) : d.type === 'cash' ? 5 : 3.2))
      .attr('fill', (d) => colors[d.type]).attr('stroke', 'var(--card)').attr('stroke-width', 1)
      .append('title').text((d) => d.type === 'mule' ? `${d.id} · mule score ${(d.score || 0).toFixed(2)}` : d.type === 'cash' ? `${d.id} · cash-out` : `${d.id} · victim (${d.d})`);
    sim.nodes(gNodes).on('tick', () => {
      svg.select('.links').selectAll('line').attr('x1', (d) => d.source.x).attr('y1', (d) => d.source.y).attr('x2', (d) => d.target.x).attr('y2', (d) => d.target.y);
      svg.select('.nodes').selectAll('circle').attr('cx', (d) => (d.x = Math.max(6, Math.min(W - 6, d.x)))).attr('cy', (d) => (d.y = Math.max(6, Math.min(H - 6, d.y))));
    });
    sim.force('link').links(gLinks);
    sim.alpha(full ? 1 : 0.3).restart();
  }

  // ---------- model + drift tabs ----------
  const M = metrics;
  const row = (name, m, note) => `<tr><td><b>${name}</b>${note ? `<br><span class="mute">${note}</span>` : ''}</td><td class="num">${m.pr_auc.toFixed(3)}</td><td class="num">${pct(m['recall_at_1pct_fpr'])}</td><td class="num">${pct(m.legit_friction_rate + m.legit_hold_rate, 2)}</td><td class="num">${money(m.money_saved)}</td><td class="num">${money(m.fraud_amount)}</td></tr>`;
  const kinds = Object.keys(M.test.by_kind);
  const imp = Object.entries(M.global_importance).slice(0, 10), maxImp = imp[0][1];
  const ci = M.graph_effect_bootstrap_95ci;
  $('#modelCard').innerHTML = `
    <h2>Results on data the model never saw</h2>
    <div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">PR-AUC</th><th class="num">Recall at 1% false alarms</th><th class="num">Real customers interrupted</th><th class="num">Money saved</th><th class="num">Fraud in period</th></tr></thead><tbody>
      ${row('MuleWatch (test week)', M.test, 'days 43–49, same tactics as training')}
      ${row('Without graph features', M.ablation_without_graph_test, 'same week, ablation')}
      ${row('Typical hand-written rule', M.rules_baseline_test, '"new payee and 3× usual amount → hold"')}
      ${row('MuleWatch after scammers adapt', M.drift, 'days 50–59, new tactics: why monitoring matters')}
    </tbody></table></div>
    <p class="mute">PR-AUC is the honest metric when fraud is rare (accuracy would be 99.5% for a model that never flags anything). Thresholds were picked on a separate validation week to minimise expected cost: friction ≥ ${M.thresholds.friction}, hold ≥ ${M.thresholds.hold}.</p>
    <h3>Does the graph job earn its keep? (bootstrap, 95% intervals)</h3>
    <p>PR-AUC gain from graph features: <b>+${ci.pr_auc_gain[0].toFixed(3)} to +${ci.pr_auc_gain[1].toFixed(3)}</b>, a real improvement in ranking. Dollar effect in one test week: <b>${money(ci.dollars_saved[0])} to ${money(ci.dollars_saved[1])}</b>. The interval includes zero, so one week of data can't prove the money effect. A bank would settle it by running both versions side by side ("shadow mode").</p>
    <h3>Catch rate by fraud type</h3>
    <div class="tablewrap"><table><thead><tr><th>Type</th><th class="num">Test week</th><th class="num">After tactics change</th></tr></thead><tbody>
      ${kinds.map((k) => `<tr><td>${esc(TRUTH[k] || k)}</td><td class="num">${pct(M.test.by_kind[k].caught)} <span class="mute">(n=${M.test.by_kind[k].n})</span></td><td class="num">${M.drift.by_kind[k] ? pct(M.drift.by_kind[k].caught) + ` <span class="mute">(n=${M.drift.by_kind[k].n})</span>` : '–'}</td></tr>`).join('')}
    </tbody></table></div>
    <h3>What the model relies on most (mean |SHAP|)</h3>
    ${imp.map(([f, v]) => `<div class="imp"><span>${esc(spec.reasons[f])}</span><div class="b" style="width:${(v / maxImp) * 100}%"></div><span class="mute" style="font-family:var(--mono)">${v.toFixed(2)}</span></div>`).join('')}`;
  if (drift) {
    $('#driftCard').innerHTML = `
      <h2>Drift monitor: did the scammers change tactics?</h2>
      <div class="verdict"><b>${esc(drift.verdict)}</b> · PR-AUC fell from ${drift.pr_auc_reference.toFixed(3)} to ${drift.pr_auc_current.toFixed(3)} (−${drift.pr_auc_drop.toFixed(3)}).</div>
      <p class="mute">Compares fraud payments in the last stable week (days 43–49) with the newest data (days 50–59) using the Population Stability Index (PSI &gt; 0.25 = major shift) and an Evidently report. In CI this exits with code 2, which triggers retraining.</p>
      <div class="tablewrap"><table><thead><tr><th>Feature (fraud payments)</th><th class="num">PSI</th><th class="num">Before</th><th class="num">Now</th><th>What it means</th></tr></thead><tbody>
      ${drift.per_feature.slice(0, 7).map((r) => `<tr><td>${esc(spec.reasons[r.feature])}</td><td class="num">${(r.psi_fraud || 0).toFixed(2)}</td><td class="num">${r.fraud_mean_ref}</td><td class="num">${r.fraud_mean_cur}</td><td class="mute">${esc(({ receiver_age_days_log: 'Crews now use older, bought mule accounts', log_amount: 'Smaller, split payments', amount_vs_usual: 'Amounts closer to normal for the victim', session_minutes: 'Shorter sessions: less obvious coaching', app_switches: 'Fewer app switches', sender_tenure_years: 'Different victims targeted' })[r.feature] || '')}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  resetState();
})();
