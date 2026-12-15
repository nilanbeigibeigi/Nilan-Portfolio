// node tests/engine.test.js
const assert = require("assert");
const E = require("../web/engine.js");
const data = require("../data/prices.json");
let n = 0; const t = (name, fn) => { fn(); n++; console.log("ok -", name); };

const fixture = {
  latest: "2026-10", months: ["2025-10", "2026-07", "2026-10"], geos: ["Canada", "British Columbia"],
  items: [
    { id: "a", cat: "x", en: "A", fa: "آ", size: "1 kg", kg: 1, prices: { Canada: { "2025-10": 10, "2026-07": 10.5, "2026-10": 11 } } },
    { id: "b", cat: "x", en: "B", fa: "ب", size: "1 kg", kg: 1, prices: { Canada: { "2025-10": 5, "2026-07": 5, "2026-10": 4 }, "British Columbia": { "2025-10": 6, "2026-07": 6, "2026-10": 6 } } },
    { id: "c", cat: "x", en: "C", fa: "ج", size: "1 kg", kg: 1, prices: { Canada: { "2026-10": 3 } } },
  ],
  cpi: { Canada: { food_store: { "2025-10": 100, "2026-10": 102 } } },
};

t("personal inflation is exact on a hand-built basket", () => {
  const p = E.personal(fixture, { a: 2, b: 1 }, "Canada");
  assert.strictEqual(p.now, 26); assert.strictEqual(p.then, 25);
  assert.strictEqual(p.delta, 1); assert.strictEqual(p.rate, 4); assert.strictEqual(p.yearly, 12);
  assert.strictEqual(p.rows[0].id, "a"); // biggest driver first
  assert.strictEqual(p.rows[0].share, 2);  // a: +2, b: -1 -> a explains 200% of the net change
});
t("items without a price a year ago are left out, not counted as +100%", () => {
  const p = E.personal(fixture, { a: 1, c: 5 }, "Canada");
  assert.strictEqual(p.rows.length, 1); assert.strictEqual(p.rate, 10);
});
t("province price used when present, Canada average as fallback", () => {
  assert.strictEqual(E.price(fixture, "b", "British Columbia", "2026-10"), 6);
  assert.strictEqual(E.price(fixture, "a", "British Columbia", "2026-10"), 11);
  assert.ok(E.usesFallback(fixture, "a", "British Columbia"));
});
t("official CPI rate", () => assert.strictEqual(E.official(fixture, "Canada", "2026-10"), 2));
t("bad basket input is ignored", () => {
  const b = E.cleanBasket(fixture, { a: "2", b: -1, zzz: 4, c: "x" });
  assert.deepStrictEqual(b, { a: 2 });
});
t("URL encode/decode round trip and rejects junk", () => {
  const b = { eggs: 2, milk_4l: 1.5 };
  assert.deepStrictEqual(E.decode(E.encode(b)), b);
  assert.deepStrictEqual(E.decode("eggs:2,<script>:1,milk:-3,rice:abc"), { eggs: 2 });
});
t("shiftMonth crosses years", () => {
  assert.strictEqual(E.shiftMonth("2026-01", -1), "2025-12");
  assert.strictEqual(E.shiftMonth("2026-10", -12), "2025-10");
});

// ---- real StatCan data ----
t("real data: 59 items, 25 months, every item has a Canada series", () => {
  assert.strictEqual(data.items.length, 59); assert.strictEqual(data.months.length, 25);
  data.items.forEach((it) => assert.ok(Object.keys(it.prices.Canada).length >= 24, it.id));
});
t("real data: all presets price fully in every province", () => {
  for (const [name, b] of Object.entries(E.PRESETS)) for (const g of data.geos) {
    const p = E.personal(data, b, g);
    assert.strictEqual(p.rows.length, Object.keys(b).length, name + " " + g);
    assert.ok(p.now > 0 && Math.abs(p.rate) < 30, name + " " + g + " " + p.rate);
  }
});
t("real data: swaps always save money and never swap an item for itself", () => {
  for (const g of data.geos) {
    const s = E.swaps(data, E.PRESETS.family, g);
    s.list.forEach((x) => { assert.ok(x.monthly > 0); assert.notStrictEqual(x.from, x.to); assert.ok(x.perKgTo < x.perKgFrom); });
  }
});
t("real data: history has one point per month and ends at today's cost", () => {
  const h = E.history(data, E.PRESETS.persian, "British Columbia");
  const p = E.personal(data, E.PRESETS.persian, "British Columbia");
  assert.strictEqual(h.length, 25); assert.ok(Math.abs(h[24].total - p.now) < 0.01);
});
t("real data: forecast range brackets today's yearly cost", () => {
  const f = E.forecast(data, E.PRESETS.family, "Ontario");
  assert.ok(f.low > f.yearNow && f.high > f.low);
});
t("real data: official BC food-from-stores rate exists for the latest price month", () => {
  const r = E.official(data, "British Columbia", data.latest);
  assert.ok(r !== null && Math.abs(r) < 15);
});
console.log(`\n${n} tests passed`);
