(function () {
  'use strict';
  const E = window.TariffEngine, D = window.TariffData;
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = (n, d) => (n < 0 ? '−' : '') + '$' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: d == null ? 2 : d, maximumFractionDigits: d == null ? 2 : d });
  const pct = (x) => (x * 100).toFixed(0) + '%';
  const FLAG = { US: '🇺🇸', IN: '🇮🇳', IT: '🇮🇹', ES: '🇪🇸', TR: '🇹🇷', CN: '🇨🇳', VN: '🇻🇳', AE: '🇦🇪', CA: '🇨🇦' };
  const CNAME = { US: 'United States', IN: 'India', IT: 'Italy', ES: 'Spain', TR: 'Türkiye', CN: 'China', VN: 'Vietnam', AE: 'UAE', CA: 'Canada' };
  const STATUS = { healthy: 'Healthy', watch: 'Watch', thin: 'Thin', losing: 'Losing money' };

  let fx = Object.assign({}, D.FX_FALLBACK.rates), fxDate = D.FX_FALLBACK.date, fxLive = false;
  let selected = 'TOM-796', activePreset = 'today', evald = [], cmp = null;

  // ---- theme ----
  const root = document.documentElement;
  try { const t = localStorage.getItem('tp-theme'); if (t) root.dataset.theme = t; } catch (e) {}
  $('#theme').onclick = () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('tp-theme', root.dataset.theme); } catch (e) {}
  };

  // ---- tabs ----
  document.querySelectorAll('.tabs button').forEach((b) => (b.onclick = () => {
    document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('on', x === b));
    document.querySelectorAll('.panel').forEach((p) => p.classList.toggle('on', p.id === 'p-' + b.dataset.tab));
  }));

  // ---- live FX from the Bank of Canada Valet API ----
  async function loadFx() {
    const series = ['USD', 'EUR', 'INR', 'TRY', 'CNY'].map((c) => 'FX' + c + 'CAD').join(',');
    try {
      const ctl = new AbortController(); const tm = setTimeout(() => ctl.abort(), 6000);
      const r = await fetch(`https://www.bankofcanada.ca/valet/observations/${series}/json?recent=1`, { signal: ctl.signal });
      clearTimeout(tm);
      const j = await r.json(); const obs = j.observations[j.observations.length - 1];
      for (const k of Object.keys(obs)) if (k.startsWith('FX')) fx[k.slice(2, 5)] = +obs[k].v;
      fxDate = obs.d; fxLive = true;
    } catch (e) { fxLive = false; }
    render();
  }

  // ---- scenario controls ----
  const ids = ['sUS', 'sFX', 'sFR', 'sOT', 'sTM'];
  function scenario() {
    const surtax = { US: +$('#sUS').value };
    const oc = $('#oCountry').value; surtax[oc] = (surtax[oc] || 0) + +$('#sOT').value;
    return { surtax, fxShockPct: +$('#sFX').value, freightPct: +$('#sFR').value, indiaDeal: $('#sIN').checked, targetMargin: +$('#sTM').value / 100 };
  }
  function setControls(sc) {
    const s = Object.assign({ surtax: {}, fxShockPct: 0, freightPct: 0, indiaDeal: false }, sc);
    $('#sUS').value = s.surtax.US || 0; $('#sFX').value = s.fxShockPct; $('#sFR').value = s.freightPct; $('#sOT').value = 0; $('#sIN').checked = !!s.indiaDeal;
  }
  ids.forEach((id) => ($('#' + id).oninput = () => { activePreset = null; render(); }));
  $('#sIN').onchange = $('#oCountry').onchange = () => { activePreset = null; render(); };
  $('#presets').innerHTML = D.PRESETS.map((p) => `<button data-k="${p.key}">${esc(p.label)}</button>`).join('');
  $('#presets').querySelectorAll('button').forEach((b) => (b.onclick = () => {
    activePreset = b.dataset.k; setControls(D.PRESETS.find((p) => p.key === b.dataset.k).sc); render();
  }));

  function render() {
    const sc = scenario();
    const fxv = +$('#sFX').value;
    $('#vUS').textContent = $('#sUS').value + '%'; $('#vFX').textContent = (fxv > 0 ? '+' : '') + fxv + '%' + (fxv < 0 ? ' (stronger)' : '');
    $('#vFR').textContent = (+$('#sFR').value > 0 ? '+' : '') + $('#sFR').value + '%'; $('#vOT').textContent = $('#sOT').value + '%'; $('#vTM').textContent = $('#sTM').value + '%';
    $('#presets').querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.k === activePreset));
    $('#companyPill').textContent = `Demo: ${D.COMPANY.name} (fictional) · ${D.COMPANY.skus} imported products · ${D.COMPANY.city}`;
    const fp = $('#fxPill'); fp.className = 'pill ' + (fxLive ? 'live' : 'off');
    fp.textContent = `${fxLive ? 'Live' : 'Saved'} Bank of Canada rates · ${fxDate} · USD ${fx.USD.toFixed(4)} · EUR ${fx.EUR.toFixed(4)}`;

    evald = E.evaluate(D.catalog, fx, sc);
    cmp = E.compare(D.catalog, fx, { targetMargin: sc.targetMargin }, sc);
    renderKpis(sc); renderTable(sc); renderDetail(sc); renderSourcing(sc); renderAlerts(sc);
  }

  function renderKpis(sc) {
    const atRisk = evald.filter((e) => e.status !== 'healthy').length;
    const savings = evald.reduce((s, e) => s + (e.switchTo ? e.switchTo.perYear : 0), 0);
    const dProfit = cmp.profitAfter - cmp.profitBefore;
    $('#kpis').innerHTML = [
      [money(cmp.totalYear, 0), 'extra landed cost per year vs. today', cmp.totalYear > 0 ? 'bad' : cmp.totalYear < 0 ? 'good' : ''],
      [money(cmp.profitAfter, 0), `gross profit per year (${dProfit >= 0 ? '+' : '−'}${money(Math.abs(dProfit), 0).replace('−', '')} vs. today)`, dProfit < 0 ? 'bad' : ''],
      [`${atRisk} of ${evald.length}`, 'products below your target margin', atRisk ? 'bad' : 'good'],
      [money(savings, 0), 'saved per year by switching suppliers', savings ? 'good' : ''],
    ].map(([b, s, c]) => `<div class="kpi ${c}"><b>${b}</b><span>${s}</span></div>`).join('');
    const losing = evald.filter((e) => e.status === 'losing');
    const worst = [...cmp.rows].sort((a, b) => b.deltaYear - a.deltaYear)[0];
    let t;
    if (Math.abs(cmp.totalYear) < 1) t = `Under today's rules, ${evald.filter((e) => e.status === 'healthy').length} of ${evald.length} products hit your ${pct(sc.targetMargin)} target. ${evald.filter((e) => e.status !== 'healthy').map((e) => e.product.name).join(', ') || 'None'} ${atRisk === 1 ? 'is' : 'are'} already below it. Try a scenario above to stress-test the catalog.`;
    else t = `This scenario adds ${money(cmp.totalYear, 0)} a year to what you pay to land your goods${worst && worst.deltaYear > 0 ? `, mostly on ${worst.name.toLowerCase()} (${money(worst.deltaYear, 0)})` : ''}. ` +
      (losing.length ? `${losing.map((e) => e.product.name).join(', ')} would sell at a loss. ` : '') +
      (cmp.newlyAtRisk.length ? `${cmp.newlyAtRisk.length} product${cmp.newlyAtRisk.length > 1 ? 's drop' : ' drops'} below your target margin. ` : '') +
      (savings ? `Switching suppliers where it makes sense would claw back ${money(savings, 0)} a year.` : '');
    $('#summary').textContent = t;
  }

  function stack(e) {
    const L = e.landed, p = e.product.shelfPrice, base = Math.max(p, L.total);
    const seg = [[L.value, 'var(--c1)', 'Product'], [L.freight, 'var(--c2)', 'Freight'], [L.duty, 'var(--c3)', 'Duty'], [L.surtax, 'var(--c4)', 'Extra tariff'], [L.insurance + L.brokerage, 'var(--c6)', 'Insurance + broker'], [Math.max(0, p - L.total), 'var(--c5)', 'Margin']];
    return `<div class="stack" title="${esc(seg.map((s) => s[2] + ' ' + money(s[0])).join(' · '))}">${seg.map(([v, c]) => `<i style="width:${(v / base) * 100}%;background:${c}"></i>`).join('')}</div>`;
  }

  function renderTable(sc) {
    $('#prodTable tbody').innerHTML = evald.map((e) => `
      <tr data-sku="${e.product.sku}" class="${e.product.sku === selected ? 'sel' : ''}">
        <td><b>${esc(e.product.name)}</b><br><span class="mute">${e.product.sku} · HS ${e.product.hs}</span></td>
        <td>${FLAG[e.current.origin] || ''} ${esc(e.current.supplier)}<br><span class="mute">${CNAME[e.current.origin]} · ${esc(e.current.treatment)}</span></td>
        <td>${stack(e)}</td>
        <td class="num">${money(e.landed.total)}</td>
        <td class="num">${money(e.product.shelfPrice)}</td>
        <td><span class="chip ${e.status}">${pct(e.margin)} · ${STATUS[e.status]}</span></td>
        <td class="num">${e.priceGap > 0.005 ? `${money(e.priceForTarget)}<br><span class="mute">+${money(e.priceGap)}</span>` : '<span class="mute">on target</span>'}</td>
      </tr>`).join('');
    document.querySelectorAll('#prodTable tbody tr').forEach((tr) => (tr.onclick = () => { selected = tr.dataset.sku; renderTable(sc); renderDetail(sc); if (matchMedia('(max-width:820px)').matches) $('#detail').scrollIntoView({ behavior: 'smooth' }); }));
  }

  function renderDetail(sc) {
    const e = evald.find((x) => x.product.sku === selected); if (!e) return;
    const before = cmp.rows.find((r) => r.sku === selected).before;
    const L = e.landed, B = before.landed;
    const line = (label, a, b, note) => `<tr><td>${label}${note ? `<br><span class="mute">${note}</span>` : ''}</td><td class="num">${money(b)}</td><td class="num"><b>${money(a)}</b></td></tr>`;
    $('#detail').innerHTML = `
      <div class="card">
        <h2>${esc(e.product.name)}: cost per unit</h2>
        <table class="brk"><thead><tr><th></th><th class="num">Today</th><th class="num">Scenario</th></tr></thead><tbody>
          ${line('Product cost', L.value, B.value, `${e.current.unitCost} ${e.current.currency} × ${L.fxRate.toFixed(4)}`)}
          ${line('Freight', L.freight, B.freight, `${e.current.freightPerKg}/kg × ${e.product.kgPerUnit} kg`)}
          ${line('Duty', L.duty, B.duty, `${(L.dutyRate * 100).toFixed(1)}% · ${esc(e.current.treatment)}`)}
          ${line('Extra tariff', L.surtax, B.surtax, L.surtaxRate ? `${(L.surtaxRate * 100).toFixed(0)}% on ${CNAME[e.current.origin]} goods` : 'none')}
          ${line('Insurance + broker', L.insurance + L.brokerage, B.insurance + B.brokerage)}
          <tr><td><b>Landed cost</b></td><td class="num">${money(B.total)}</td><td class="num"><b>${money(L.total)}</b></td></tr>
          <tr><td>Margin at ${money(e.product.shelfPrice)}</td><td class="num">${pct(before.margin)}</td><td class="num"><b>${pct(e.margin)}</b></td></tr>
        </tbody></table>
        <p class="mute">GST paid at the border: ${money(L.gst)} per unit (recoverable as an input tax credit, so not counted in cost). ${e.product.unitsPerYear.toLocaleString('en-US')} units a year → landed cost ${money(e.yearlyCost, 0)}, gross profit ${money(e.yearlyProfit, 0)}.</p>
      </div>
      <div class="card">
        <h2>Options for this product</h2>
        ${e.options.map((op, i) => `
          <div class="opt ${i === 0 ? 'best' : ''}">
            <div class="top"><b>${FLAG[op.offer.origin] || ''} ${esc(op.offer.supplier)}</b><span>${op.offer.id === e.current.id ? '<span class="chip plain">current</span> ' : ''}${i === 0 ? '<span class="chip healthy">cheapest</span>' : ''}</span></div>
            <div class="mute">${CNAME[op.offer.origin]} · ${op.offer.unitCost} ${op.offer.currency} · ${op.offer.leadDays} days lead time · min order ${op.offer.minOrderUnits.toLocaleString('en-US')} · risk ${op.risk}/100</div>
            <div style="margin-top:4px">Landed <b>${money(op.landed.total)}</b> · margin <span class="chip ${E.marginStatus(op.margin, sc.targetMargin)}">${pct(op.margin)}</span></div>
          </div>`).join('')}
        ${e.switchTo ? `<p><b>Recommendation:</b> switch to ${esc(e.switchTo.option.offer.supplier)}. Saves ${pct(e.switchTo.saving)} per unit, about ${money(e.switchTo.perYear, 0)} a year.${e.switchTo.riskier ? ` It is a riskier supplier (${e.switchTo.option.offer.leadDays}-day lead time, minimum order ${e.switchTo.option.offer.minOrderUnits.toLocaleString('en-US')}), but you are losing money on every unit now. Order early and keep a safety stock.` : ''}</p>`
          : e.options.length > 1 ? `<p class="mute">No switch recommended: ${whyNot(e)}</p>` : '<p class="mute">Only one supplier on file. Finding a second source would reduce risk.</p>'}
      </div>`;
  }

  function whyNot(e) {
    const b = e.options[0];
    if (b.offer.id === e.current.id) return 'your current supplier is already the cheapest here.';
    const saving = (e.landed.total - b.landed.total) / e.landed.total;
    if (saving < 0.05) return `${esc(b.offer.supplier)} is only ${pct(saving)} cheaper, not enough to justify changing.`;
    return `${esc(b.offer.supplier)} is ${pct(saving)} cheaper but much riskier (risk ${b.risk} vs ${E.riskScore(e.current)}: ${b.offer.leadDays}-day lead time, minimum order ${b.offer.minOrderUnits.toLocaleString('en-US')}).`;
  }
  function renderSourcing(sc) {
    const moves = evald.filter((e) => e.switchTo).sort((a, b) => b.switchTo.perYear - a.switchTo.perYear);
    const single = evald.filter((e) => e.options.length === 1);
    $('#sourcing').innerHTML = `
      <div class="card" style="margin-bottom:16px"><h2>Recommended switches under this scenario</h2>
      ${moves.length ? `<div class="tablewrap"><table><thead><tr><th>Product</th><th>From</th><th>To</th><th class="num">Saving / unit</th><th class="num">Per year</th><th>Trade-off</th></tr></thead><tbody>
        ${moves.map((e) => { const to = e.switchTo.option; return `<tr><td><b>${esc(e.product.name)}</b></td><td>${FLAG[e.current.origin]} ${esc(e.current.supplier)}</td><td>${FLAG[to.offer.origin]} ${esc(to.offer.supplier)}</td><td class="num">${pct(e.switchTo.saving)}</td><td class="num">${money(e.switchTo.perYear, 0)}</td><td class="mute">${e.switchTo.riskier ? '<b>Riskier, but stops a loss</b> · ' : ''}${to.offer.leadDays} days lead (now ${e.current.leadDays}) · risk ${to.risk} vs ${E.riskScore(e.current)}${to.offer.minOrderUnits > e.current.minOrderUnits ? ` · min order ${to.offer.minOrderUnits.toLocaleString('en-US')}` : ''}</td></tr>`; }).join('')}
      </tbody></table></div>` : '<p class="mute">No switch is worth it under this scenario. Your current suppliers are the best value once risk is included.</p>'}
      </div>
      <div class="card"><h2>Single-source products</h2>
        <p class="mute">Products with only one supplier on file. If that supplier's country gets hit, you have no fallback.</p>
        <ul>${single.map((e) => `<li><b>${esc(e.product.name)}</b>: only ${esc(e.current.supplier)} (${CNAME[e.current.origin]})</li>`).join('') || '<li>None. Every product has a backup.</li>'}</ul>
      </div>`;
  }

  function renderAlerts(sc) {
    const al = E.alerts(evald, sc);
    const C = { critical: ['var(--loss)', 'var(--lossbg)', 'Losing money'], high: ['var(--thin)', 'var(--thinbg)', 'Margin alert'], opportunity: ['var(--ok)', 'var(--okbg)', 'Opportunity'] };
    $('#alertList').innerHTML = al.length ? al.map((a) => `<div class="alert" style="--c:${C[a.level][0]};--bgc:${C[a.level][1]}"><b>${C[a.level][2]}:</b> ${esc(a.text)}</div>`).join('') : '<p class="mute">Nothing to report this week. Every product is on target.</p>';
    $('#lambdaJson').textContent = JSON.stringify({ run: new Date().toISOString().slice(0, 10) + 'T15:00:00Z', fx_source: 'bankofcanada.ca/valet', fx_date: fxDate,
      scenario: activePreset || 'custom', products_checked: evald.length, alerts: al.slice(0, 4).map((a) => ({ level: a.level, sku: a.sku })), sns_message_sent: al.length > 0 }, null, 2);
  }

  // ---- invoice → HS ----
  $('#invIn').value = D.SAMPLE_INVOICE;
  $('#invSample').onclick = () => { $('#invIn').value = D.SAMPLE_INVOICE; readInvoice(); };
  $('#invGo').onclick = readInvoice;
  function readInvoice() {
    const rows = E.parseInvoiceCsv($('#invIn').value);
    if (!rows.length) { $('#invOut').innerHTML = '<h2>Result</h2><p class="mute">No lines found.</p>'; return; }
    let total = 0, missing = 0;
    const html = rows.map((r) => {
      const rate = fx[r.currency] || (r.currency === 'CAD' ? 1 : null);
      const cad = rate ? r.qty * r.unitPrice * rate : null; if (cad) total += cad; else missing++;
      const top = r.hs[0];
      return `<div class="opt"><div class="top"><b>${esc(r.description)}</b><span class="mute">${r.qty.toLocaleString('en-US')} × ${r.unitPrice} ${esc(r.currency)} ${FLAG[r.origin] || ''}</span></div>
        ${top ? `<div style="margin-top:4px"><span class="chip plain">HS ${top.hs}</span> ${esc(top.desc)} <span class="mute">· ${Math.round(top.confidence * 100)}% sure</span></div><div class="mute">${esc(top.why)}${r.hs[1] ? ` Also possible: ${r.hs.slice(1).map((h) => h.hs + ' ' + h.desc).join('; ')}.` : ''}</div>`
          : '<div class="mute" style="margin-top:4px">No confident match. Ask your customs broker to classify this line.</div>'}
        <div class="mute">Customs value: ${cad ? money(cad) : 'unknown currency'}</div></div>`;
    }).join('');
    $('#invOut').innerHTML = `<h2>Result</h2>${html}<p><b>Shipment customs value: ${money(total)}</b>${missing ? ` (+${missing} line(s) in unknown currency)` : ''} at ${fxLive ? 'live' : 'saved'} Bank of Canada rates (${fxDate}).</p><p class="mute">Suggestions only. A licensed customs broker makes the final classification.</p>`;
  }

  setControls({}); render(); readInvoice(); loadFx();
})();
