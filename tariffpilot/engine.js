/* TariffPilot engine — landed cost, tariff/FX shock scenarios, sourcing comparison,
 * margin alerts and HS-code suggestions for small importers.
 * Pure functions: same math as aws/lambda/landed_cost.py and the dbt models.
 * Works in the browser (window.TariffEngine) and in Node (module.exports).
 */
(function (root) {
  'use strict';
  const round2 = (n) => Math.round(n * 100) / 100;

  /** Default scenario: today's rules, no shock. */
  const BASE_SCENARIO = {
    name: 'Today',
    surtax: { US: 0, IN: 0, IT: 0, ES: 0, TR: 0, CN: 0, VN: 0, AE: 0, CA: 0 }, // extra % on customs value by origin
    fxShockPct: 0,          // + = CAD weakens vs every currency
    freightPct: 0,          // + = freight rates up
    indiaDeal: false,       // India–Canada CEPA: MFN duty on India-origin goes to 0
    targetMargin: 0.32,     // owner's target gross margin
  };

  /**
   * Landed cost for ONE unit of a supplier offer.
   * Canada assesses duty on the FOB transaction value in CAD; GST is recoverable for
   * registered importers, so it is shown separately and not added to cost.
   */
  function landedCost(offer, product, fx, sc) {
    sc = Object.assign({}, BASE_SCENARIO, sc || {});
    const rate = offer.currency === 'CAD' ? 1 : fx[offer.currency] * (1 + sc.fxShockPct / 100); // shock never applies to CAD prices
    if (!rate) throw new Error('No FX rate for ' + offer.currency);
    const value = offer.unitCost * rate;                                    // customs value, CAD
    const freight = offer.freightPerKg * product.kgPerUnit * (1 + sc.freightPct / 100);
    let dutyRate = offer.dutyRate;                                          // MFN or preferential (e.g. CUSMA 0)
    if (sc.indiaDeal && offer.origin === 'IN') dutyRate = 0;
    const duty = value * dutyRate;
    const surtaxRate = (sc.surtax[offer.origin] || 0) / 100;
    const surtax = value * surtaxRate;
    const insurance = value * 0.005;
    const brokerage = offer.brokeragePerOrder / offer.unitsPerOrder;
    const total = value + freight + duty + surtax + insurance + brokerage;
    return {
      fxRate: rate, value: round2(value), freight: round2(freight), duty: round2(duty), surtax: round2(surtax),
      insurance: round2(insurance), brokerage: round2(brokerage), total: round2(total), dutyRate, surtaxRate,
      gst: round2((value + duty + surtax) * 0.05),
    };
  }

  function marginStatus(m, target) {
    if (m < 0) return 'losing';
    if (m < target - 0.08) return 'thin';
    if (m < target) return 'watch';
    return 'healthy';
  }

  /** Evaluate every product under a scenario. */
  function evaluate(catalog, fx, sc) {
    sc = Object.assign({}, BASE_SCENARIO, sc || {});
    return catalog.products.map((p) => {
      const current = p.offers.find((o) => o.id === p.currentOffer);
      const lc = landedCost(current, p, fx, sc);
      const margin = (p.shelfPrice - lc.total) / p.shelfPrice;
      const priceForTarget = round2(lc.total / (1 - sc.targetMargin));
      const options = p.offers.map((o) => {
        const c = landedCost(o, p, fx, sc);
        return { offer: o, landed: c, margin: (p.shelfPrice - c.total) / p.shelfPrice, risk: riskScore(o) };
      }).sort((a, b) => a.landed.total - b.landed.total);
      const best = options[0];
      const curRisk = riskScore(current);
      let switchTo = null;
      if (best.offer.id !== current.id) {
        const saving = (lc.total - best.landed.total) / lc.total;
        const rescue = margin < 0 && best.margin > 0;           // losing money today: accept more risk to stop the bleeding
        if (saving >= 0.05 && (best.risk <= curRisk + 15 || rescue))
          switchTo = { option: best, saving, perYear: round2((lc.total - best.landed.total) * p.unitsPerYear), riskier: best.risk > curRisk + 15 };
      }
      return {
        product: p, current, landed: lc, margin, status: marginStatus(margin, sc.targetMargin), priceForTarget,
        priceGap: round2(priceForTarget - p.shelfPrice), options, switchTo,
        yearlyCost: round2(lc.total * p.unitsPerYear), yearlyProfit: round2((p.shelfPrice - lc.total) * p.unitsPerYear),
      };
    });
  }

  /** 0–100 supply risk: lead time, distance from a stable route, single-supplier dependency. */
  function riskScore(o) {
    let r = 0;
    r += Math.min(40, Math.max(0, (o.leadDays - 7) * 0.8));
    r += { low: 0, medium: 15, high: 30 }[o.routeRisk || 'low'];
    r += o.minOrderUnits > 2000 ? 10 : 0;
    r += o.newSupplier ? 15 : 0;
    return Math.round(Math.min(100, r));
  }

  /** Compare the same catalog under two scenarios → what changes. */
  function compare(catalog, fx, scA, scB) {
    const a = evaluate(catalog, fx, scA), b = evaluate(catalog, fx, scB);
    const rows = a.map((x, i) => ({ sku: x.product.sku, name: x.product.name, before: x, after: b[i],
      deltaUnit: round2(b[i].landed.total - x.landed.total), deltaYear: round2((b[i].landed.total - x.landed.total) * x.product.unitsPerYear) }));
    const totalYear = round2(rows.reduce((s, r) => s + r.deltaYear, 0));
    const profitBefore = round2(a.reduce((s, r) => s + r.yearlyProfit, 0));
    const profitAfter = round2(b.reduce((s, r) => s + r.yearlyProfit, 0));
    return { rows, totalYear, profitBefore, profitAfter, newlyAtRisk: rows.filter((r) => r.before.status === 'healthy' && r.after.status !== 'healthy') };
  }

  /** Alerts the scheduled Lambda would send. */
  function alerts(evaluated, sc) {
    const out = [];
    for (const e of evaluated) {
      if (e.status === 'losing') out.push({ level: 'critical', sku: e.product.sku, text: `${e.product.name} now LOSES $${Math.abs(round2(e.product.shelfPrice - e.landed.total)).toFixed(2)} per unit. Landed cost $${e.landed.total.toFixed(2)} vs. shelf $${e.product.shelfPrice.toFixed(2)}.` });
      else if (e.status === 'thin') out.push({ level: 'high', sku: e.product.sku, text: `${e.product.name} margin fell to ${(e.margin * 100).toFixed(0)}% (target ${(sc.targetMargin * 100).toFixed(0)}%). Price for target: $${e.priceForTarget.toFixed(2)}.` });
      if (e.switchTo) out.push({ level: 'opportunity', sku: e.product.sku, text: `Switching ${e.product.name} to ${e.switchTo.option.offer.supplier} (${e.switchTo.option.offer.origin}) saves ${(e.switchTo.saving * 100).toFixed(0)}% ≈ $${Math.round(e.switchTo.perYear).toLocaleString('en-US')}/yr.` });
    }
    const order = { critical: 0, high: 1, opportunity: 2 };
    return out.sort((a, b) => order[a.level] - order[b.level]);
  }

  // ---------- HS code suggester (explainable keyword rules; always confirm with a broker) ----------
  const HS_RULES = [
    { hs: '0802.51', desc: 'Pistachios, in shell', any: ['pistachio'], not: ['shelled', 'kernel'] },
    { hs: '0802.52', desc: 'Pistachios, shelled', all: ['pistachio'], any: ['shelled', 'kernel'] },
    { hs: '0802.12', desc: 'Almonds, shelled', all: ['almond'], any: ['shelled', 'kernel', 'blanched', 'sliced', ''] },
    { hs: '0801.32', desc: 'Cashew nuts, shelled', all: ['cashew'] },
    { hs: '0802.22', desc: 'Hazelnuts, shelled', all: ['hazelnut'] },
    { hs: '0804.10', desc: 'Dates, fresh or dried', any: ['date', 'medjool', 'deglet'] },
    { hs: '0813.10', desc: 'Apricots, dried', all: ['apricot'], any: ['dried', 'dry'] },
    { hs: '0806.20', desc: 'Grapes, dried (raisins)', any: ['raisin', 'sultana'] },
    { hs: '0910.20', desc: 'Saffron', any: ['saffron'] },
    { hs: '0909.31', desc: 'Cumin seeds, neither crushed nor ground', all: ['cumin'], not: ['ground', 'powder'] },
    { hs: '0910.30', desc: 'Turmeric', any: ['turmeric'] },
    { hs: '0908.31', desc: 'Cardamom, neither crushed nor ground', all: ['cardamom'], not: ['ground', 'powder'] },
    { hs: '0902.30', desc: 'Black tea, packs ≤ 3 kg', all: ['tea'], any: ['black', 'assam', 'darjeeling', 'ceylon', 'earl grey'] },
    { hs: '0902.10', desc: 'Green tea, packs ≤ 3 kg', all: ['tea'], any: ['green'] },
    { hs: '1006.30', desc: 'Rice, semi- or wholly milled (e.g. white basmati)', all: ['rice'], not: ['brown'] },
    { hs: '1006.20', desc: 'Rice, husked (brown)', all: ['rice', 'brown'] },
    { hs: '1509.20', desc: 'Olive oil, extra virgin', all: ['olive', 'oil'], any: ['extra virgin', 'evoo'] },
    { hs: '1509.90', desc: 'Olive oil, other (refined/blended)', all: ['olive', 'oil'], not: ['extra virgin', 'evoo'] },
    { hs: '2002.10', desc: 'Tomatoes, whole or in pieces, preserved', all: ['tomato'], any: ['canned', 'peeled', 'whole', 'diced', 'tin'] },
    { hs: '2103.20', desc: 'Tomato ketchup and sauces', all: ['tomato'], any: ['ketchup', 'sauce', 'paste'] },
    { hs: '2008.99', desc: 'Fruit preparations n.e.s. (e.g. pomegranate molasses)', any: ['molasses', 'fruit paste'] },
    { hs: '0409.00', desc: 'Natural honey', any: ['honey'] },
    { hs: '1704.90', desc: 'Sugar confectionery (e.g. Turkish delight, nougat)', any: ['turkish delight', 'lokum', 'nougat', 'gaz', 'candy'] },
    { hs: '2009.89', desc: 'Juice of other single fruit', all: ['juice'] },
    { hs: '3301.29', desc: 'Essential oils / flower waters (check: rosewater may be 3302 or 2106)', any: ['rosewater', 'rose water', 'orange blossom'] },
    { hs: '0712.90', desc: 'Dried vegetables n.e.s. (e.g. dried herbs, fenugreek)', any: ['dried herb', 'fenugreek', 'dried mint', 'dried dill'] },
    { hs: '0813.40', desc: 'Other dried fruit (e.g. dried lime, barberry)', any: ['dried lime', 'black lime', 'barberr', 'dried mulberr'] },
  ];
  function suggestHs(text) {
    const t = ' ' + String(text || '').toLowerCase().replace(/[^a-z0-9\s-]/g, ' ') + ' ';
    const has = (w) => w === '' || t.includes(w);
    const out = [];
    for (const r of HS_RULES) {
      if (r.all && !r.all.every(has)) continue;
      if (r.not && r.not.some((w) => w && t.includes(w))) continue;
      const anyHits = r.any ? r.any.filter((w) => w && t.includes(w)) : [];
      if (r.any && !r.any.includes('') && !anyHits.length) continue;
      const matched = [...(r.all || []), ...anyHits];
      const conf = Math.min(0.95, 0.55 + 0.15 * matched.length + (r.not ? 0.05 : 0));
      out.push({ hs: r.hs, desc: r.desc, confidence: round2(conf), why: `Matched "${matched.join('", "')}"${r.not ? `; ruled out ${r.not.filter(Boolean).map((x) => '"' + x + '"').join(', ')}` : ''}.` });
    }
    return out.sort((a, b) => b.confidence - a.confidence).slice(0, 3);
  }

  /** Parse a pasted CSV invoice: description,qty,unit_price,currency,origin */
  function parseInvoiceCsv(text) {
    const lines = String(text).trim().split(/\r?\n/).filter(Boolean);
    if (!lines.length) return [];
    const head = lines[0].toLowerCase();
    const body = /desc|item|product/.test(head) ? lines.slice(1) : lines;
    return body.map((l) => {
      const c = l.split(',').map((x) => x.trim());
      return { description: c[0], qty: +c[1] || 0, unitPrice: +c[2] || 0, currency: (c[3] || 'USD').toUpperCase(), origin: (c[4] || '').toUpperCase(), hs: suggestHs(c[0]) };
    });
  }

  const api = { BASE_SCENARIO, landedCost, evaluate, compare, alerts, riskScore, suggestHs, parseInvoiceCsv, marginStatus, round2 };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.TariffEngine = api;
})(typeof window !== 'undefined' ? window : globalThis);
