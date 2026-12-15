// Run: node tests/engine.test.js
const assert = require('assert');
const E = require('../engine.js'), D = require('../data.js');
const r = E.analyze(D.build(), D.CONTEXT);
const by = (rule) => r.alerts.filter((a) => a.rule === rule);
let n = 0; const test = (name, fn) => { fn(); n++; console.log('✓', name); };

test('finds all five planted scenarios as separate incidents', () => assert.strictEqual(r.incidents.length, 5));
test('account takeover chain is one critical incident', () => {
  const i = r.incidents.find((x) => x.users.includes('priya.nair'));
  assert.strictEqual(i.severity, 'critical');
  ['phish_link', 'spray', 'spray_success', 'mfa', 'fwd'].forEach((k) => assert(i.rules.includes(k), k));
});
test('malware chain links email, process and beacon', () => {
  const i = r.incidents.find((x) => x.hosts.includes('HL-LT-02'));
  ['phish_attach', 'office_shell', 'beacon'].forEach((k) => assert(i.rules.includes(k), k));
});
test('encoded PowerShell is decoded', () => assert(by('office_shell')[0].evidence.some((e) => e.includes('DownloadString'))));
test('MFA fatigue counted 11 denies then approval', () => assert(/11 denied/.test(by('mfa')[0].title)));
test('VPN-style travel and big upload are marked maybe-benign', () => {
  assert(r.incidents.find((x) => x.users.includes('lena.kowalski')).maybeBenign);
  assert(r.incidents.find((x) => x.hosts.includes('HL-LT-04')).maybeBenign);
});
test('no alerts on admin PowerShell or Windows time sync', () => {
  assert(!r.alerts.some((a) => a.entities.host === 'HL-LT-08'));
  assert(!r.alerts.some((a) => /time\.windows\.com/.test(a.title)));
  assert(r.reviewed.length >= 3);
});
test('legit vendor emails are not flagged', () => assert(!r.alerts.some((a) => /omar|ravi|aisha|dana/.test(a.entities.user || ''))));
test('phish scorer: look-alike domain + link mismatch = phishing', () => {
  const s = E.scoreEmail(E.parseRawEmail(D.SAMPLE_EMAILS['Fake vendor (invoice portal)']), D.CONTEXT);
  assert.strictEqual(s.verdict, 'phishing');
});
test('phish scorer: CEO wire request = suspicious BEC', () => {
  const s = E.scoreEmail(E.parseRawEmail(D.SAMPLE_EMAILS['CEO gift-card / wire request']), D.CONTEXT);
  assert.strictEqual(s.kind, 'bec'); assert(s.score >= 40);
});
test('phish scorer: real vendor notice is ok', () => {
  assert.strictEqual(E.scoreEmail(E.parseRawEmail(D.SAMPLE_EMAILS['Real vendor notice (safe)']), D.CONTEXT).verdict, 'ok');
});
test('look-alike normaliser', () => assert.strictEqual(E._internal.deconfuse('rnicr0soft'), E._internal.deconfuse('microsoft')));
test('empty log set gives no incidents', () => assert.strictEqual(E.analyze([], D.CONTEXT).incidents.length, 0));
console.log(`\n${n} tests passed`);
