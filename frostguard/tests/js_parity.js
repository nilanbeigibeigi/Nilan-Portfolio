// node tests/js_parity.js  -> replays the recorded trace through web/detect.js and prints events as JSON
const { UnitDetector } = require('../web/detect.js');
const tr = require('./fixtures/parity_trace.json');
const dets = tr.units.map((u) => new UnitDetector(u.id, u.limit, u.setpoint, u.hyst, u.freezer));
const out = [];
for (const row of tr.readings) row.forEach((x, u) => { for (const e of dets[u].update(...x)) out.push([e.unit, e.type, e.level, e.t]); });
process.stdout.write(JSON.stringify(out));
