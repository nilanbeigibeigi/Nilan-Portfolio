/* PriceCheck engine: pure functions, no DOM. Works in the browser and in Node (tests). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.PCEngine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Published outlook for 2027 food prices (Canada's Food Price Report 2027, Dec 2026): +1.5% to +3.5%.
  const OUTLOOK = { low: 1.5, high: 3.5, label: "Canada's Food Price Report 2027" };

  // Same food, cheaper form. Swaps keep the same weight, so savings are conservative.
  const SWAPS = [
    { from: "ground_beef", to: "chicken_thigh", share: 0.5 },
    { from: "ground_beef", to: "lentils", share: 0.3 },
    { from: "beef_stew", to: "chicken_drum", share: 0.5 },
    { from: "beef_stew", to: "dry_beans", share: 0.3 },
    { from: "chicken_breast", to: "chicken_thigh", share: 0.5 },
    { from: "chicken_breast", to: "chicken_whole", share: 0.5 },
    { from: "salmon", to: "tuna", share: 0.5 },
    { from: "pork_loin", to: "chicken_drum", share: 0.5 },
    { from: "milk_2l", to: "milk_4l", share: 1 },
    { from: "butter", to: "margarine", share: 0.5 },
    { from: "strawberries", to: "frozen_strawb", share: 0.5 },
    { from: "broccoli", to: "frozen_broc", share: 0.5 },
    { from: "peppers", to: "frozen_mixed", share: 0.5 },
    { from: "olive_oil", to: "canola", share: 0.5 },
    { from: "tofu", to: "lentils", share: 0.3 },
    { from: "cheese", to: "yogurt", share: 0.25 },
  ];

  const PRESETS = {
    student: { eggs: 2, milk_2l: 3, bread: 3, pasta: 4, rice: 1, chicken_thigh: 2, bananas: 2, apples: 2, canned_tom: 2, cheese: 1, cereal: 2, coffee: 1, onions: 1, peanut_butter: 0.5, frozen_mixed: 2, toothpaste: 0.5, shampoo: 0.3, detergent: 0.3 },
    family: { milk_4l: 6, eggs: 6, bread: 6, cheese: 3, yogurt: 4, butter: 2, chicken_whole: 4, chicken_breast: 3, ground_beef: 3, salmon: 1, apples: 4, bananas: 4, oranges: 3, grapes: 2, potatoes: 2, tomatoes: 3, onions: 2, carrots: 2, cucumber: 6, lettuce: 4, broccoli: 4, pasta: 4, rice: 2, cereal: 4, flour: 1, sugar: 0.5, canola: 0.5, coffee: 1, orange_juice: 4, canned_tom: 3, peanut_butter: 1, toothpaste: 1, shampoo: 1, detergent: 1 },
    persian: { rice: 3, lentils: 1, dry_beans: 1, chicken_thigh: 3, chicken_whole: 2, beef_stew: 2, ground_beef: 2, yogurt: 6, cheese: 1, eggs: 3, milk_4l: 2, pita: 6, tomatoes: 4, onions: 4, cucumber: 10, potatoes: 1, lemons: 6, tea: 3, sugar: 1, canola: 1, canned_tom: 2, oranges: 3, apples: 3, grapes: 1 },
    veggie: { tofu: 4, lentils: 2, dry_beans: 1, canned_beans: 4, eggs: 3, soy_milk: 4, yogurt: 3, cheese: 2, rice: 2, pasta: 3, bread: 4, broccoli: 4, peppers: 1, tomatoes: 3, onions: 2, carrots: 2, frozen_mixed: 3, bananas: 3, apples: 3, avocado: 6, peanut_butter: 1, olive_oil: 0.5, coffee: 1 },
  };

  function index(data) {
    if (!data._idx) data._idx = Object.fromEntries(data.items.map((it) => [it.id, it]));
    return data._idx;
  }

  function shiftMonth(m, n) {
    const [y, mo] = m.split("-").map(Number);
    const d = new Date(Date.UTC(y, mo - 1 + n, 1));
    return d.toISOString().slice(0, 7);
  }

  /** Price of one package in a province for a month; falls back to the Canada average. */
  function price(data, id, geo, month) {
    const it = index(data)[id];
    if (!it) return null;
    const s = it.prices[geo] || it.prices.Canada || {};
    const v = s[month];
    return v == null ? null : v;
  }

  function usesFallback(data, id, geo) {
    const it = index(data)[id];
    return !!it && !it.prices[geo];
  }

  function cleanBasket(data, basket) {
    const idx = index(data);
    const out = {};
    for (const [id, q] of Object.entries(basket || {})) {
      const n = Number(q);
      if (idx[id] && isFinite(n) && n > 0) out[id] = Math.min(n, 999);
    }
    return out;
  }

  /** Monthly cost of a basket at a given month's prices. Items missing that month are skipped. */
  function cost(data, basket, geo, month) {
    let total = 0, count = 0;
    for (const [id, q] of Object.entries(cleanBasket(data, basket))) {
      const p = price(data, id, geo, month);
      if (p != null) { total += p * q; count++; }
    }
    return { total: round(total), count };
  }

  /** Personal inflation: the same basket priced now vs 12 months earlier. */
  function personal(data, basket, geo, month) {
    month = month || data.latest;
    const prev = shiftMonth(month, -12);
    const b = cleanBasket(data, basket);
    const rows = [];
    let now = 0, then = 0;
    for (const [id, q] of Object.entries(b)) {
      const pn = price(data, id, geo, month), pp = price(data, id, geo, prev);
      if (pn == null || pp == null) continue; // compare like with like
      const it = index(data)[id];
      const cn = pn * q, cp = pp * q;
      now += cn; then += cp;
      rows.push({ id, en: it.en, fa: it.fa, size: it.size, cat: it.cat, qty: q, priceNow: pn, priceThen: pp,
        costNow: round(cn), costThen: round(cp), delta: round(cn - cp), pct: pct(pn, pp) });
    }
    const delta = now - then;
    rows.forEach((r) => { r.share = delta !== 0 ? r.delta / delta : 0; });
    rows.sort((a, b2) => b2.delta - a.delta);
    return { month, prev, now: round(now), then: round(then), delta: round(delta),
      yearly: round(delta * 12), rate: then > 0 ? pct(now, then) : null, rows };
  }

  /** Official CPI year-over-year change for a province and month. key: all | food | food_store */
  function official(data, geo, month, key) {
    key = key || "food_store";
    const g = data.cpi[geo] || data.cpi.Canada;
    const s = g && g[key];
    if (!s) return null;
    const a = s[month], b = s[shiftMonth(month, -12)];
    return a != null && b != null ? pct(a, b) : null;
  }

  /** Monthly basket cost for every month in the data, priced only on items present all along. */
  function history(data, basket, geo) {
    const b = cleanBasket(data, basket);
    const ids = Object.keys(b).filter((id) => data.months.every((m) => price(data, id, geo, m) != null));
    return data.months.map((m) => ({ month: m, total: round(ids.reduce((t, id) => t + price(data, id, geo, m) * b[id], 0)) }));
  }

  /** Biggest price moves in a province over 12 months and the last 3 months. */
  function movers(data, geo, month) {
    month = month || data.latest;
    const out = [];
    for (const it of data.items) {
      const pn = price(data, it.id, geo, month);
      const p12 = price(data, it.id, geo, shiftMonth(month, -12));
      const p3 = price(data, it.id, geo, shiftMonth(month, -3));
      if (pn == null || p12 == null) continue;
      out.push({ id: it.id, en: it.en, fa: it.fa, size: it.size, price: pn, yoy: pct(pn, p12), m3: p3 != null ? pct(pn, p3) : null });
    }
    const up = out.filter((r) => r.yoy > 0).sort((a, b) => b.yoy - a.yoy);
    const down = out.filter((r) => r.yoy < 0).sort((a, b) => a.yoy - b.yoy);
    return { up, down, all: out };
  }

  /** Best cheaper swap for each item in the basket, with monthly savings at today's prices. */
  function swaps(data, basket, geo, month) {
    month = month || data.latest;
    const idx = index(data);
    const b = cleanBasket(data, basket);
    const best = {};
    for (const s of SWAPS) {
      const q = b[s.from];
      if (!q) continue;
      const f = idx[s.from], t = idx[s.to];
      const pf = price(data, s.from, geo, month), pt = price(data, s.to, geo, month);
      if (pf == null || pt == null) continue;
      const perKgFrom = pf / f.kg, perKgTo = pt / t.kg;
      const kgMoved = q * f.kg * s.share;
      const saving = kgMoved * (perKgFrom - perKgTo);
      if (saving <= 0.25) continue;
      const cand = { from: s.from, to: s.to, share: s.share, fromEn: f.en, fromFa: f.fa, toEn: t.en, toFa: t.fa,
        perKgFrom: round(perKgFrom), perKgTo: round(perKgTo), kgMoved: round(kgMoved), monthly: round(saving), yearly: round(saving * 12) };
      if (!best[s.from] || cand.monthly > best[s.from].monthly) best[s.from] = cand;
    }
    const list = Object.values(best).sort((a, c) => c.monthly - a.monthly);
    return { list, monthly: round(list.reduce((t, x) => t + x.monthly, 0)), yearly: round(list.reduce((t, x) => t + x.yearly, 0)) };
  }

  /** Next-12-month cost: published outlook range plus "if your items keep their current pace". */
  function forecast(data, basket, geo, month) {
    const p = personal(data, basket, geo, month);
    const yearNow = p.now * 12;
    const pace = p.rate == null ? null : Math.max(-10, Math.min(25, p.rate));
    return {
      yearNow: round(yearNow),
      low: round(yearNow * (1 + OUTLOOK.low / 100)),
      high: round(yearNow * (1 + OUTLOOK.high / 100)),
      pace: pace == null ? null : round(yearNow * (1 + pace / 100)),
      paceRate: pace,
      outlook: OUTLOOK,
    };
  }

  function encode(basket) {
    return Object.entries(basket).filter(([, q]) => q > 0).map(([id, q]) => id + ":" + (+q).toString()).join(",");
  }

  function decode(str) {
    const out = {};
    String(str || "").split(",").forEach((pair) => {
      const [id, q] = pair.split(":");
      const n = parseFloat(q);
      if (id && /^[a-z0-9_]+$/.test(id) && isFinite(n) && n > 0) out[id] = n;
    });
    return out;
  }

  function pct(a, b) { return b ? Math.round((a / b - 1) * 1000) / 10 : null; }
  function round(x) { return Math.round(x * 100) / 100; }

  return { OUTLOOK, SWAPS, PRESETS, price, usesFallback, cost, personal, official, history, movers, swaps, forecast, encode, decode, shiftMonth, cleanBasket };
});
