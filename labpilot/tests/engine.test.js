// Run: node --test tests/
const test = require("node:test");
const assert = require("node:assert");
const E = require("../engine.js");
const SAMPLES = require("../samples.js");

const run = id => E.analyse(E.parseReport(SAMPLES.find(s => s.id === id).text));
const get = (a, key) => a.results.find(r => r.key === key);

test("parses every sample line it should", () => {
  assert.strictEqual(E.parseReport(SAMPLES[0].text).length, 11);
  assert.strictEqual(E.parseReport(SAMPLES[1].text).length, 10);
  assert.strictEqual(E.parseReport(SAMPLES[2].text).length, 6);
  assert.strictEqual(E.parseReport(SAMPLES[3].text).length, 7);
});

test("routine report: mild urgency, correct flags", () => {
  const a = run("routine");
  assert.strictEqual(a.overall, "mild");
  assert.strictEqual(get(a, "hemoglobin").status, "low");
  assert.strictEqual(get(a, "ldl").status, "high");
  assert.strictEqual(get(a, "hdl").status, "normal");
  assert.strictEqual(get(a, "egfr").status, "normal");
  assert.strictEqual(get(a, "hba1c").status, "normal");
  assert.strictEqual(get(a, "hba1c").name, "Hemoglobin A1c");
});

test("notable report routes to liver and thyroid specialists", () => {
  const a = run("notable");
  assert.strictEqual(a.overall, "notable");
  assert.ok(a.doctors.possibleReferrals.some(s => s.includes("Endocrinologist")));
  assert.ok(a.doctors.possibleReferrals.some(s => s.includes("hepatologist")));
  assert.strictEqual(a.doctors.first, "Family doctor or nurse practitioner");
});

test("critical potassium triggers urgent care", () => {
  const a = run("critical");
  assert.strictEqual(a.overall, "critical");
  assert.strictEqual(get(a, "potassium").level, "critical");
  assert.match(a.urgency.text, /911/);
});

test("US units: no false critical, correct flags", () => {
  const a = run("us_units");
  assert.notStrictEqual(a.overall, "critical");
  assert.strictEqual(get(a, "glucose").unit, "mg/dL");
  assert.strictEqual(get(a, "hdl").status, "low");
  assert.strictEqual(get(a, "cholesterol").status, "high");
  assert.strictEqual(get(a, "platelets").status, "normal");
});

test("critical thresholds work without a lab flag, in both unit systems", () => {
  assert.strictEqual(E.analyse([E.parseLine("Glucose 1.9 mmol/L 3.6 - 6.0")]).overall, "critical");
  assert.strictEqual(E.analyse([E.parseLine("Glucose 520 mg/dL 70 - 99")]).overall, "critical");
  assert.strictEqual(E.analyse([E.parseLine("Hemoglobin 55 g/L 120 - 160")]).overall, "critical");
  assert.strictEqual(E.analyse([E.parseLine("Hgb 5.8 g/dL 12 - 16")]).overall, "critical");
  assert.strictEqual(E.analyse([E.parseLine("Sodium 118 mmol/L 135 - 145")]).overall, "critical");
});

test("does not misread similar test names", () => {
  assert.strictEqual(E.parseLine("Mean corpuscular hemoglobin 29 pg 27 - 33"), null);
  assert.strictEqual(E.parseLine("Non-HDL Cholesterol 4.1 mmol/L < 4.2"), null);
  assert.strictEqual(E.parseLine("Patient Name: Alex"), null);
});

test("never names a medication or a diagnosis", () => {
  for (const s of SAMPLES) {
    const out = JSON.stringify(run(s.id)).toLowerCase();
    for (const word of ["statin", "metformin", "levothyroxine", "you have", "diagnos", "prescri", "dose"]) {
      if (word === "diagnos") { assert.ok(!/(?<!not )diagnos(?:e|is)\b(?! conditions)/.test(out.replace("does not diagnose conditions", "")), word); continue; }
      assert.ok(!out.includes(word), `found "${word}" in ${s.id}`);
    }
  }
});

test("care links include location", () => {
  const links = E.careLinks({ text: "Burnaby, BC" });
  assert.ok(links[0].url.includes("Burnaby"));
  assert.ok(E.careLinks({ lat: 49.25, lng: -123 })[0].url.includes("@49.25,-123"));
});
