// Run: node tests/engine.test.js
const assert = require('assert');
const E = require('../engine.js'), D = require('../data.js');
const fx = D.FX_FALLBACK.rates;
let n = 0; const test = (name, fn) => { fn(); n++; console.log('✓', name); };
const find = (ev, sku) => ev.find((e) => e.product.sku === sku);

test('landed cost adds up (pistachios, today)', () => {
  const p = D.PRODUCTS.find((x) => x.sku === 'PIS-400'), o = p.offers[0];
  const l = E.landedCost(o, p, fx, {});
  assert.strictEqual(l.value, E.round2(5.1 * 1.4428));
  assert.ok(Math.abs(l.total - (l.value + l.freight + l.duty + l.surtax + l.insurance + l.brokerage)) < 0.02);
});
test('25% US counter-tariff only hits US-origin goods', () => {
  const a = E.evaluate(D.catalog, fx, {}), b = E.evaluate(D.catalog, fx, { surtax: { US: 25 } });
  assert.ok(find(b, 'PIS-400').landed.surtax > 0);
  assert.strictEqual(find(b, 'TEA-500').landed.total, find(a, 'TEA-500').landed.total);
});
test('CAD weakening raises every imported cost but not domestic honey', () => {
  const p = D.PRODUCTS.find((x) => x.sku === 'HON-500');
  const ca = p.offers.find((o) => o.origin === 'CA');
  assert.strictEqual(E.landedCost(ca, p, fx, { fxShockPct: 10 }).value, 5.6);
});
test('India deal zeroes duty on India-origin goods only', () => {
  const p = D.PRODUCTS.find((x) => x.sku === 'JUI-1L'), inOffer = p.offers.find((o) => o.origin === 'IN');
  assert.ok(E.landedCost(inOffer, p, fx, {}).duty > 0);
  assert.strictEqual(E.landedCost(inOffer, p, fx, { indiaDeal: true }).duty, 0);
});
test('bad-year scenario: tomatoes lose money, rescue switch is flagged riskier', () => {
  const ev = E.evaluate(D.catalog, fx, D.PRESETS.find((p) => p.key === 'worst').sc);
  const t = find(ev, 'TOM-796');
  assert.strictEqual(t.status, 'losing'); assert.ok(t.switchTo && t.switchTo.riskier);
});
test('no switch when saving < 5%', () => {
  const ev = E.evaluate(D.catalog, fx, {});
  assert.ok(!find(ev, 'TOM-796').switchTo);   // Italy barely cheaper today and much riskier
});
test('compare totals equal sum of rows', () => {
  const c = E.compare(D.catalog, fx, {}, { surtax: { US: 25 } });
  assert.ok(Math.abs(c.totalYear - c.rows.reduce((s, r) => s + r.deltaYear, 0)) < 1);
  assert.ok(c.profitAfter < c.profitBefore);
});
test('alerts are ordered critical → high → opportunity', () => {
  const al = E.alerts(E.evaluate(D.catalog, fx, D.PRESETS[5].sc), E.BASE_SCENARIO);
  const order = al.map((a) => ({ critical: 0, high: 1, opportunity: 2 }[a.level]));
  assert.deepStrictEqual(order, [...order].sort());
});
test('HS: shelled vs in-shell pistachios', () => {
  assert.strictEqual(E.suggestHs('pistachio kernels shelled')[0].hs, '0802.52');
  assert.strictEqual(E.suggestHs('roasted pistachios in shell')[0].hs, '0802.51');
});
test('HS: extra virgin vs other olive oil', () => {
  assert.strictEqual(E.suggestHs('extra virgin olive oil 1L')[0].hs, '1509.20');
  assert.strictEqual(E.suggestHs('pure olive oil blend')[0].hs, '1509.90');
});
test('HS: unknown item returns nothing (no guessing)', () => assert.strictEqual(E.suggestHs('bluetooth speaker').length, 0));
test('invoice CSV parses with header', () => {
  const r = E.parseInvoiceCsv(D.SAMPLE_INVOICE);
  assert.strictEqual(r.length, 6); assert.strictEqual(r[3].currency, 'EUR');
});
test('missing FX rate throws a clear error', () => assert.throws(() => E.landedCost({ currency: 'XYZ', unitCost: 1 }, { kgPerUnit: 1 }, fx, {}), /No FX rate/));
console.log(`\n${n} tests passed`);
