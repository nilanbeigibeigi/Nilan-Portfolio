/*
 * LabPilot engine — pure JavaScript, runs entirely in the browser (and in Node for tests).
 *
 * What it does:   reads lab-report text, finds tests, compares each value to the lab's own
 *                 printed reference range, flags critical values, routes to the right type of
 *                 doctor, and writes questions to ask a doctor and a pharmacist.
 * What it never does: diagnose a disease, or suggest/recommend any medication.
 *
 * Critical (panic) thresholds: adult defaults from LabCorp's published Critical (Panic) Values
 * list (2024). Every lab sets its own; when a lab prints its own critical flag, it wins.
 */
(function (root) {
  "use strict";

  const PRIMARY = "Family doctor or nurse practitioner";

  // ---------- Knowledge base ----------
  // order matters: more specific aliases first (e.g. HDL before cholesterol)
  const TESTS = [
    { key: "hba1c", name: "Hemoglobin A1c", aliases: [/\b(hb\s*a[1l]c|hba[1l]c|a[1l]c|glycated h(a)?emoglobin|glycosylated h(a)?emoglobin)\b/i],
      system: "Blood sugar", measures: "your average blood sugar over the past 2–3 months",
      specialist: "Endocrinologist (hormone and diabetes specialist)" },
    { key: "glucose", name: "Glucose", aliases: [/\b(glucose|blood sugar|fasting glucose|fbg|fbs)\b/i],
      system: "Blood sugar", measures: "the amount of sugar in your blood at the time of the test",
      specialist: "Endocrinologist (hormone and diabetes specialist)",
      critical: { "mmol/L": [2.2, 27.8], "mg/dL": [40, 500] }, infer: v => (v > 35 ? "mg/dL" : "mmol/L") },
    { key: "egfr", name: "eGFR", aliases: [/\b(e\s*gfr|estimated gfr|glomerular filtration)\b/i],
      system: "Kidneys", measures: "an estimate of how well your kidneys filter blood",
      specialist: "Nephrologist (kidney specialist)", defaultRange: [60, null, "mL/min/1.73m²"] },
    { key: "creatinine", name: "Creatinine", aliases: [/\bcreatinine\b/i],
      system: "Kidneys", measures: "a waste product your kidneys clear from the blood",
      specialist: "Nephrologist (kidney specialist)" },
    { key: "urea", name: "Urea / BUN", aliases: [/\b(urea|bun|blood urea nitrogen)\b/i],
      system: "Kidneys", measures: "another waste product cleared by the kidneys; also affected by hydration and diet",
      specialist: "Nephrologist (kidney specialist)" },
    { key: "sodium", name: "Sodium", aliases: [/\b(sodium|na\+?)\b/i],
      system: "Electrolytes & fluids", measures: "a salt that helps control fluid balance, nerves and muscles",
      specialist: "Nephrologist (kidney specialist)", critical: { "mmol/L": [120, 160] } },
    { key: "potassium", name: "Potassium", aliases: [/\b(potassium|k\+?)\b/i],
      system: "Electrolytes & fluids", measures: "a mineral that keeps your heart rhythm and muscles working",
      specialist: "Nephrologist (kidney specialist)", critical: { "mmol/L": [2.5, 6.5] } },
    { key: "chloride", name: "Chloride", aliases: [/\b(chloride|cl-?)\b/i],
      system: "Electrolytes & fluids", measures: "a salt that works with sodium to balance fluids",
      specialist: "Nephrologist (kidney specialist)" },
    { key: "calcium", name: "Calcium", aliases: [/\bcalcium\b/i],
      system: "Bones & minerals", measures: "a mineral for bones, nerves, muscles and heart",
      specialist: "Endocrinologist (hormone specialist)",
      critical: { "mmol/L": [1.75, 3.25], "mg/dL": [7.0, 13.0] }, infer: v => (v > 5 ? "mg/dL" : "mmol/L") },
    { key: "alt", name: "ALT", aliases: [/\b(alt|sgpt|alanine aminotransferase)\b/i],
      system: "Liver", measures: "a liver enzyme that rises when liver cells are irritated",
      specialist: "Gastroenterologist / hepatologist (digestive & liver specialist)" },
    { key: "ast", name: "AST", aliases: [/\b(ast|sgot|aspartate aminotransferase)\b/i],
      system: "Liver", measures: "an enzyme found in the liver and muscles",
      specialist: "Gastroenterologist / hepatologist (digestive & liver specialist)" },
    { key: "alp", name: "Alkaline phosphatase", aliases: [/\b(alp|alk\.? phos(phatase)?|alkaline phosphatase)\b/i],
      system: "Liver", measures: "an enzyme from the liver and bones",
      specialist: "Gastroenterologist / hepatologist (digestive & liver specialist)" },
    { key: "bilirubin", name: "Bilirubin", aliases: [/\b(total )?bilirubin\b/i],
      system: "Liver", measures: "a yellow pigment made when red blood cells break down, cleared by the liver",
      specialist: "Gastroenterologist / hepatologist (digestive & liver specialist)" },
    { key: "albumin", name: "Albumin", aliases: [/\balbumin\b/i],
      system: "Liver", measures: "a protein made by the liver that keeps fluid in your blood vessels",
      specialist: "Gastroenterologist / hepatologist (digestive & liver specialist)" },
    { key: "hdl", name: "HDL cholesterol", aliases: [/(?<!non-?\s?)\bhdl\b/i],
      system: "Heart & cholesterol", measures: "'good' cholesterol that helps clear fat from the blood",
      specialist: "Cardiologist (heart specialist)" },
    { key: "ldl", name: "LDL cholesterol", aliases: [/\bldl\b/i],
      system: "Heart & cholesterol", measures: "'bad' cholesterol that can build up in blood vessels",
      specialist: "Cardiologist (heart specialist)" },
    { key: "triglycerides", name: "Triglycerides", aliases: [/\btriglycerides?\b/i],
      system: "Heart & cholesterol", measures: "a type of fat in the blood, affected by recent meals",
      specialist: "Cardiologist (heart specialist)" },
    { key: "cholesterol", name: "Total cholesterol", aliases: [/(?<!(?:hdl|ldl|non-?\s?hdl)[ -]?)\b(total )?cholesterol\b/i],
      system: "Heart & cholesterol", measures: "all the cholesterol in your blood",
      specialist: "Cardiologist (heart specialist)" },
    { key: "ft4", name: "Free T4", aliases: [/\b(free t4|ft4|free thyroxine)\b/i],
      system: "Thyroid", measures: "the main thyroid hormone in your blood",
      specialist: "Endocrinologist (hormone and thyroid specialist)" },
    { key: "tsh", name: "TSH", aliases: [/\b(tsh|thyroid stimulating hormone|thyrotropin)\b/i],
      system: "Thyroid", measures: "the signal your brain sends to tell the thyroid how hard to work",
      specialist: "Endocrinologist (hormone and thyroid specialist)" },
    { key: "neutrophils", name: "Neutrophils", aliases: [/\b(neutrophils?|neut|anc)\b/i],
      system: "Blood cells & immunity", measures: "white blood cells that fight bacterial infections",
      specialist: "Hematologist (blood specialist)", critical: { "x10^9/L": [0.5, null] }, percentGuard: true },
    { key: "wbc", name: "White blood cells (WBC)", aliases: [/\b(wbc|white blood cells?|white cell count|leukocytes?)\b/i],
      system: "Blood cells & immunity", measures: "your infection-fighting cells",
      specialist: "Hematologist (blood specialist)", critical: { "x10^9/L": [1.1, 49.9] } },
    { key: "rbc", name: "Red blood cells (RBC)", aliases: [/\b(rbc|red blood cells?|red cell count|erythrocytes?)\b/i],
      system: "Blood cells & immunity", measures: "the cells that carry oxygen around your body",
      specialist: "Hematologist (blood specialist)" },
    { key: "hemoglobin", name: "Hemoglobin", aliases: [/(?<!corpuscular )\b(h(a)?emoglobin|hgb|hb)\b(?!\s*a1c)/i],
      system: "Blood cells & immunity", measures: "the protein in red blood cells that carries oxygen",
      specialist: "Hematologist (blood specialist)",
      critical: { "g/L": [61, 214], "g/dL": [6.1, 21.4] }, infer: v => (v > 30 ? "g/L" : "g/dL") },
    { key: "hematocrit", name: "Hematocrit", aliases: [/\b(h(a)?ematocrit|hct)\b/i],
      system: "Blood cells & immunity", measures: "the share of your blood made of red blood cells",
      specialist: "Hematologist (blood specialist)" },
    { key: "mcv", name: "MCV", aliases: [/\b(mcv|mean corpuscular volume)\b/i],
      system: "Blood cells & immunity", measures: "the average size of your red blood cells",
      specialist: "Hematologist (blood specialist)" },
    { key: "platelets", name: "Platelets", aliases: [/\b(platelets?|plt|platelet count)\b/i],
      system: "Blood cells & immunity", measures: "cell pieces that help your blood clot",
      specialist: "Hematologist (blood specialist)", critical: { "x10^9/L": [21, null] } },
    { key: "inr", name: "INR", aliases: [/\b(inr|pt\/inr|international normali[sz]ed ratio)\b/i],
      system: "Blood clotting", measures: "how long your blood takes to clot",
      specialist: "Hematologist (blood specialist)", critical: { "ratio": [null, 4.9] } },
    { key: "ferritin", name: "Ferritin", aliases: [/\bferritin\b/i],
      system: "Iron & vitamins", measures: "your body's stored iron",
      specialist: "Hematologist (blood specialist)" },
    { key: "iron", name: "Iron", aliases: [/\b(serum )?iron\b(?!.*binding)/i],
      system: "Iron & vitamins", measures: "the iron moving in your blood right now",
      specialist: "Hematologist (blood specialist)" },
    { key: "b12", name: "Vitamin B12", aliases: [/\b(vitamin b-?12|b-?12|cobalamin)\b/i],
      system: "Iron & vitamins", measures: "a vitamin for nerves and red blood cells",
      specialist: "Hematologist (blood specialist)" },
    { key: "vitd", name: "Vitamin D", aliases: [/\b(vitamin d|25-?oh|25-hydroxy)\b/i],
      system: "Iron & vitamins", measures: "a vitamin for bones and immunity",
      specialist: "Endocrinologist (hormone specialist)" },
    { key: "crp", name: "C-reactive protein (CRP)", aliases: [/\b(hs-?crp|crp|c-reactive protein)\b/i],
      system: "Inflammation", measures: "a general marker of inflammation in the body",
      specialist: "Internal medicine specialist" },
  ];

  const UNIT_RE = /(x\s*10\s*\^?\s*\*?\s*\d+\s*\/\s*(?:l|ul|µl|μl|mm3)|10\s*\^?\s*\d+\s*\/\s*l|e\d+\/l|mmol\/mol|mmol\/l|meq\/l|[µμu]mol\/l|nmol\/l|pmol\/l|mg\/dl|g\/dl|g\/l|mg\/l|ng\/ml|[µμu]g\/l|pg\/ml|m[iu]u\/l|[µμu]iu\/ml|iu\/l|u\/l|ml\/min(?:\/1\.73\s*m(?:2|²))?|fl\b|pg\b|%)/i;
  const NUM = "(\\d+(?:[.,]\\d+)?)";

  function toNum(s) { return s == null ? null : parseFloat(String(s).replace(",", ".")); }

  function normUnit(u) {
    if (!u) return "";
    const s = u.toLowerCase().replace(/\s+/g, "");
    if (/10\^?\*?(9|3)|e9|e3/.test(s)) return "x10^9/L"; // x10^9/L == x10^3/uL numerically
    if (s === "meq/l") return "mmol/L";
    const map = { "mmol/l": "mmol/L", "mg/dl": "mg/dL", "g/dl": "g/dL", "g/l": "g/L", "%": "%" };
    return map[s] || u.trim();
  }

  function findTest(line) {
    for (const t of TESTS) for (const re of t.aliases) { const m = line.match(re); if (m) return { test: t, index: m.index + m[0].length }; }
    return null;
  }

  // ---------- Parsing ----------
  function parseLine(raw) {
    const line = raw.replace(/[|]/g, " ").replace(/\s+/g, " ").trim();
    const hit = findTest(line);
    if (!hit) return null;
    let rest = line.slice(hit.index);
    const unitMatch = rest.match(UNIT_RE);
    const unit = unitMatch ? normUnit(unitMatch[0]) : "";
    if (unitMatch) rest = rest.replace(unitMatch[0], " ");
    rest = rest.replace(UNIT_RE, " "); // a second unit (e.g. in the range column)

    let low = null, high = null;
    let r = rest.match(new RegExp(NUM + "\\s*(?:-|–|—|to)\\s*" + NUM));
    if (r) { low = toNum(r[1]); high = toNum(r[2]); rest = rest.replace(r[0], " "); }
    else if ((r = rest.match(new RegExp("(<|≤|<=|less than)\\s*" + NUM, "i")))) { high = toNum(r[2]); rest = rest.replace(r[0], " "); }
    else if ((r = rest.match(new RegExp("(>|≥|>=|greater than)\\s*" + NUM, "i")))) { low = toNum(r[2]); rest = rest.replace(r[0], " "); }

    const v = rest.match(new RegExp("(?:^|\\s)" + NUM + "(?=\\s|$|[a-z*])", "i"));
    if (!v) return null;
    const flag = (rest.match(/\b(HH|LL|H|L|HIGH|LOW|CRIT(?:ICAL)?|\*\*?)\b/i) || [])[1] || "";
    return { key: hit.test.key, name: hit.test.name, value: toNum(v[1]), unit, low, high, labFlag: flag.toUpperCase(), source: line };
  }

  function parseReport(text) {
    const seen = new Set(), rows = [];
    for (const line of String(text).split(/\r?\n/)) {
      const row = parseLine(line);
      if (row && !seen.has(row.key)) { seen.add(row.key); rows.push(row); }
    }
    return rows;
  }

  // ---------- Analysis ----------
  const LEVEL = { normal: 0, unknown: 0, mild: 1, notable: 2, critical: 3 };

  function criticalHit(test, row) {
    if (!test.critical) return false;
    if (test.percentGuard && row.unit === "%") return false;
    let unit = row.unit;
    if (!test.critical[unit]) unit = test.infer ? test.infer(row.value) : Object.keys(test.critical)[0];
    if (test.key === "inr") unit = "ratio";
    const c = test.critical[unit];
    if (!c) return false;
    return (c[0] != null && row.value < c[0]) || (c[1] != null && row.value > c[1]);
  }

  function analyseRow(row) {
    const test = TESTS.find(t => t.key === row.key);
    let { low, high } = row;
    let rangeSource = "lab";
    if (low == null && high == null && test.defaultRange) { [low, high] = test.defaultRange; rangeSource = "typical"; }
    let status = "unknown", level = "unknown";
    if (low != null || high != null) {
      status = (low != null && row.value < low) ? "low" : (high != null && row.value > high) ? "high" : "normal";
      level = status === "normal" ? "normal" : "mild";
      if (status !== "normal") {
        const width = (low != null && high != null) ? (high - low) : Math.abs((high ?? low) || 1);
        const gap = status === "low" ? low - row.value : row.value - high;
        if (width > 0 && gap / width > 0.5) level = "notable";
      }
    } else if (/^H|^L/.test(row.labFlag)) {
      status = row.labFlag.startsWith("H") ? "high" : "low"; level = "mild";
    }
    if (/^(HH|LL|CRIT)/.test(row.labFlag) || criticalHit(test, row)) level = "critical";
    return { ...row, low, high, rangeSource, status, level, system: test.system, measures: test.measures, specialist: test.specialist };
  }

  const URGENCY = {
    critical: { label: "Get urgent care now", tone: "critical",
      text: "One or more values are in the range labs treat as critical. If your doctor or the lab has not already contacted you, call 911 (or your local emergency number) or go to the nearest emergency department now." },
    notable: { label: "Book a doctor visit within the next few days", tone: "notable",
      text: "Some values are well outside the lab's range. They are often explained by simple things, but a doctor should review them soon." },
    mild: { label: "Mention at your next appointment", tone: "mild",
      text: "A few values are slightly outside range. This is very common and frequently not serious; ask your doctor what they mean for you." },
    normal: { label: "All checked values are within range", tone: "normal",
      text: "Everything LabPilot could read is inside the lab's printed range. Your doctor can still tell you what the full report means for you." },
  };

  function analyse(rows) {
    const results = rows.filter(r => r && Number.isFinite(r.value)).map(analyseRow);
    const top = results.reduce((m, r) => Math.max(m, LEVEL[r.level]), 0);
    const overall = ["normal", "mild", "notable", "critical"][top];
    const flagged = results.filter(r => r.status === "high" || r.status === "low" || r.level === "critical");

    const specialists = [...new Set(flagged.map(r => r.specialist))];
    const systems = [...new Set(flagged.map(r => r.system))];
    const doctorQs = flagged.flatMap(r => [
      `My ${r.name} is ${r.status} (${r.value}${r.unit ? " " + r.unit : ""}). What could explain that for me?`,
    ]);
    if (flagged.length) {
      doctorQs.push("Should any of these tests be repeated, and when?",
        "Do these results change anything I should do now, or should we watch them over time?",
        specialists.length ? `Would a referral to a ${specialists[0].split(" (")[0].toLowerCase()} be useful?` : "Do I need any follow-up?");
    }
    const pharmacistQs = flagged.length ? [
      `Could any medicine, supplement or herbal product I take affect my ${flagged.map(r => r.name).slice(0, 3).join(", ")} results?`,
      "Are there interactions I should know about between what I currently take?",
      "Is there anything I should avoid until I see my doctor?",
    ] : ["Do any of my current medicines or supplements need routine blood tests?"];

    return {
      results, overall, urgency: URGENCY[overall], systems,
      doctors: { first: PRIMARY, possibleReferrals: specialists,
        note: "In Canada and many other places, specialists usually need a referral from your family doctor or nurse practitioner." },
      questions: { doctor: doctorQs, pharmacist: pharmacistQs },
      disclaimer: "LabPilot explains numbers on a report. It does not diagnose conditions or recommend medications. Only a health professional who knows your history can interpret your results.",
    };
  }

  // ---------- Care finder ----------
  const HEALTH_LINES = {
    "CA-BC": "HealthLink BC: call 811 (nurse, dietitian and pharmacist advice, 24/7)",
    "CA-ON": "Health811: call 811",
    "CA-AB": "Health Link: call 811",
    "CA-QC": "Info-Santé: call 811",
    "CA-other": "Most Canadian provinces offer a nurse line at 811",
    "US": "Call the nurse line on your insurance card, or your doctor's after-hours line",
    "other": "Contact your local health service or doctor's office",
  };

  function careLinks(place) {
    const where = place && place.lat != null ? `@${place.lat},${place.lng},13z` : "";
    const near = place && place.text ? " near " + place.text : (where ? "" : " near me");
    const q = s => `https://www.google.com/maps/search/${encodeURIComponent(s + near)}/${where}`;
    return [
      { label: "Walk-in clinics", url: q("walk-in clinic") },
      { label: "Family doctors accepting patients", url: q("family doctor accepting new patients") },
      { label: "Medical labs (for repeat tests)", url: q("medical laboratory blood test") },
      { label: "Pharmacies", url: q("pharmacy") },
      { label: "Emergency departments", url: q("hospital emergency") },
    ];
  }

  const api = { TESTS, parseLine, parseReport, analyse, careLinks, HEALTH_LINES };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LabEngine = api;
})(typeof window !== "undefined" ? window : globalThis);
