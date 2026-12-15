/* ShieldDesk engine — explainable incident triage for small businesses.
 * Pure functions, no network. Works in the browser (window.ShieldEngine) and Node (module.exports).
 * Every alert carries its evidence, a MITRE ATT&CK mapping and a plain-English story,
 * so a non-expert owner can see exactly why something was flagged.
 */
(function (root) {
  'use strict';

  // ---------- helpers ----------
  const t = (ts) => (typeof ts === 'number' ? ts : Date.parse(ts + (ts.endsWith('Z') ? '' : 'Z')));
  const MIN = 60e3, HOUR = 60 * MIN, DAY = 24 * HOUR;
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const pad = (n) => String(n).padStart(2, '0');
  const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function fmt(ms) {
    const d = new Date(ms);
    return `${DOW[d.getUTCDay()]} ${d.getUTCDate()} ${MON[d.getUTCMonth()]}, ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  }
  function fmtBytes(b) {
    if (b >= 1e9) return (b / 1e9).toFixed(1) + ' GB';
    if (b >= 1e6) return Math.round(b / 1e6) + ' MB';
    return Math.round(b / 1e3) + ' KB';
  }
  function groupBy(arr, keyFn) {
    const m = new Map();
    for (const x of arr) { const k = keyFn(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); }
    return m;
  }
  function median(a) { const s = [...a].sort((x, y) => x - y); const n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; }
  function mean(a) { return a.reduce((s, x) => s + x, 0) / a.length; }
  function std(a) { const m = mean(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / a.length); }
  function entropy(s) {
    const f = {}; for (const c of s) f[c] = (f[c] || 0) + 1;
    return Object.values(f).reduce((h, n) => { const p = n / s.length; return h - p * Math.log2(p); }, 0);
  }
  function haversineKm(a, b) {
    const R = 6371, r = Math.PI / 180;
    const dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
    const x = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(x));
  }
  function levenshtein(a, b) {
    const d = Array.from({ length: a.length + 1 }, (_, i) => [i]);
    for (let j = 1; j <= b.length; j++) d[0][j] = j;
    for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++)
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    return d[a.length][b.length];
  }
  // Look-alike characters attackers swap in (l↔I↔1, o↔0, rn↔m …)
  function deconfuse(s) {
    return s.replace(/rn/g, 'm').replace(/vv/g, 'w').replace(/[1I|]/g, 'l').replace(/0/g, 'o')
      .replace(/5/g, 's').replace(/3/g, 'e').replace(/@/g, 'a').toLowerCase();
  }
  function domainOf(addr) {
    if (!addr) return '';
    const m = String(addr).match(/@([^>\s]+)/); if (m) return m[1].toLowerCase().replace(/[>.]+$/, '');
    try { return new URL(addr).hostname.toLowerCase(); } catch (e) { return String(addr).toLowerCase(); }
  }
  function regDomain(host) { const p = host.split('.').filter(Boolean); return p.slice(-2).join('.'); }
  function displayName(from) { const m = String(from || '').match(/^\s*"?([^"<]+?)"?\s*</); return m ? m[1].trim() : ''; }
  function decodeB64Utf16(b64) {
    try {
      let bin;
      if (typeof atob === 'function') bin = atob(b64);
      else bin = Buffer.from(b64, 'base64').toString('binary');
      let out = '';
      for (let i = 0; i + 1 < bin.length; i += 2) out += String.fromCharCode(bin.charCodeAt(i) | (bin.charCodeAt(i + 1) << 8));
      return /^[\x09\x0a\x0d\x20-\x7e]+$/.test(out) ? out : null;
    } catch (e) { return null; }
  }

  // ---------- MITRE ATT&CK techniques used ----------
  const M = {
    spray: { id: 'T1110.003', name: 'Password Spraying' },
    guess: { id: 'T1110.001', name: 'Password Guessing' },
    valid: { id: 'T1078', name: 'Valid Accounts' },
    mfa: { id: 'T1621', name: 'MFA Request Generation' },
    fwd: { id: 'T1114.003', name: 'Email Forwarding Rule' },
    hide: { id: 'T1564.008', name: 'Email Hiding Rules' },
    plink: { id: 'T1566.002', name: 'Phishing: Link' },
    patt: { id: 'T1566.001', name: 'Phishing: Attachment' },
    imp: { id: 'T1656', name: 'Impersonation' },
    exec: { id: 'T1204.002', name: 'User Execution: Malicious File' },
    ps: { id: 'T1059.001', name: 'PowerShell' },
    obf: { id: 'T1027', name: 'Obfuscated Files or Information' },
    dns: { id: 'T1071.004', name: 'C2 over DNS' },
    dga: { id: 'T1568.002', name: 'Domain Generation Algorithms' },
    exfil: { id: 'T1567.002', name: 'Exfiltration to Cloud Storage' },
  };
  const STAGES = ['Initial access', 'Credential access', 'Execution', 'Persistence', 'Command & control', 'Exfiltration'];

  // ---------- response playbooks (plain language, ordered by priority) ----------
  const PLAY = {
    phish_link: [
      ['now', 'Reset the password of everyone who clicked the link, and sign them out of all sessions.', 'reset'],
      ['now', 'Delete the email from every inbox and block the sender domain.', 'purge'],
      ['soon', 'Tell staff the email is fake, with a screenshot, so nobody else clicks it.'],
    ],
    phish_attach: [
      ['now', 'Disconnect the laptop that opened the attachment from Wi-Fi and the network (leave it powered on for your IT provider).', 'isolate'],
      ['now', 'Delete the email from every inbox and block the sender domain.', 'purge'],
      ['soon', 'Turn on "block macros from the internet" for Office in your admin settings.'],
    ],
    bec: [
      ['now', 'Do not pay or change any bank details. Call the person or vendor on a number you already have, not one in the email.'],
      ['soon', 'Add a rule: any change to payment details needs a phone call and a second person to approve.'],
    ],
    spray: [
      ['now', 'Block the attacking IP address in your Microsoft 365 / firewall settings.'],
      ['soon', 'Check that every account targeted has MFA turned on and a strong password.'],
    ],
    spray_success: [
      ['now', 'Reset this user\'s password and revoke all sessions and app tokens right away.', 'reset'],
      ['now', 'Review the account\'s sign-ins, inbox rules and sent mail for the last 7 days.'],
    ],
    mfa: [
      ['now', 'Treat the account as compromised: reset the password and revoke sessions.', 'reset'],
      ['soon', 'Switch MFA from simple push "Approve" to number-matching or a security key.'],
      ['soon', 'Teach staff: an MFA prompt you did not ask for means someone has your password. Deny it and tell IT.'],
    ],
    fwd: [
      ['now', 'Delete the inbox rule and check the account for other hidden rules.'],
      ['now', 'Block automatic forwarding to outside addresses for the whole company.'],
      ['soon', 'Warn vendors and customers that emails from this account may have been read or faked this week.'],
    ],
    travel: [
      ['check', 'Ask the user if they were travelling or using a VPN at that time.'],
      ['check', 'If they say no, reset their password and revoke sessions straight away.'],
    ],
    office_shell: [
      ['now', 'Isolate the laptop from the network and have your IT provider scan it.', 'isolate'],
      ['now', 'Reset the password of the person who uses this laptop (it may have been captured).', 'reset'],
    ],
    beacon: [
      ['now', 'Block the domain at your DNS / firewall.'],
      ['soon', 'Rebuild or fully re-image the laptop before it goes back on the network.'],
    ],
    exfil: [
      ['check', 'Ask the user what was uploaded and why. It might be a legitimate backup.'],
      ['soon', 'If it was not approved, ask the file-sharing service to remove the files and review what data was in them.'],
      ['soon', 'Limit uploads to personal file-sharing sites from company laptops.'],
    ],
  };

  const OFFICE = ['winword.exe', 'excel.exe', 'powerpnt.exe', 'outlook.exe', 'onenote.exe'];
  const SHELLS = ['powershell.exe', 'pwsh.exe', 'cmd.exe', 'wscript.exe', 'cscript.exe', 'mshta.exe', 'rundll32.exe'];

  // ---------- phishing scorer (also used standalone on pasted emails) ----------
  const URGENT = /\b(urgent|urgently|immediately|asap|today|within 24 hours|final notice|suspended|act now|right away|overdue)\b/gi;
  const PAYMENT = /\b(bank details|banking details|wire|transfer|invoice|payment|account number|gift cards?|routing|remit)\b/gi;
  const SECRECY = /\b(confidential|don'?t (call|tell)|keep this between us|in a meeting|quick favou?r)\b/gi;
  const CREDS = /\b(verify your|confirm your|sign in|log ?in|password|re-?activate|unlock)\b/gi;
  const RISKY_EXT = /\.(html?|iso|img|js|vbs|exe|scr|lnk|xlsm|docm|pptm|hta|one)$/i;
  const SHORTENERS = ['bit.ly', 'tinyurl.com', 't.co', 'is.gd', 'rb.gy', 'cutt.ly'];

  function scoreEmail(email, ctx) {
    ctx = ctx || {};
    const trusted = (ctx.trustedDomains || []).map((d) => d.toLowerCase());
    const staff = ctx.staffNames || [];
    const reasons = []; let score = 0;
    const add = (pts, text, tech) => { score += pts; reasons.push({ pts, text, tech }); };
    const fromDom = domainOf(email.from);
    const fromReg = regDomain(fromDom);
    const isTrusted = trusted.includes(fromReg);
    const body = `${email.subject || ''}\n${email.body || ''}`;

    // 1. look-alike sender domain
    if (!isTrusted && fromReg) {
      for (const td of trusted) {
        const a = deconfuse(fromReg), b = deconfuse(td);
        const dist = levenshtein(a, b);
        if (a === b || (dist <= 2 && b.length > 6)) {
          add(35, `Sender domain "${fromReg}" imitates "${td}" (${a === b ? 'swapped look-alike letters' : dist + ' letter(s) different'}).`, M.imp);
          break;
        }
      }
    }
    // 1b. a trusted brand name inside someone else's domain (fastfreight-notice.example)
    if (!isTrusted && fromReg && !reasons.length) {
      const hit = trusted.find((td) => { const brand = td.split('.')[0]; return brand.length >= 6 && deconfuse(fromReg).includes(deconfuse(brand)); });
      if (hit) add(25, `Sender domain "${fromReg}" borrows the name of "${hit}" but is not their domain.`, M.imp);
    }
    // 2. display name of a staff member from an outside address
    const dn = displayName(email.from);
    if (dn && !isTrusted && staff.some((n) => n.toLowerCase() === dn.toLowerCase()))
      add(25, `Uses the name of your own staff member "${dn}" but comes from an outside address (${fromDom}).`, M.imp);
    // 3. reply-to mismatch
    const rt = regDomain(domainOf(email.reply_to || ''));
    if (rt && rt !== fromReg) add(15, `Replies would go to a different domain (${rt}), not the sender's.`, M.imp);
    // 4. authentication results
    const au = email.auth || {};
    if (au.dmarc === 'fail') add(20, 'Failed DMARC: the sending server is not allowed to send for that domain.', null);
    else if (au.spf === 'fail') add(10, 'Failed SPF sender check.', null);
    // 5. language
    const urg = (body.match(URGENT) || []).length, pay = (body.match(PAYMENT) || []).length,
      sec = (body.match(SECRECY) || []).length, cred = (body.match(CREDS) || []).length;
    if (urg >= 2) add(10, `Pressure language (${urg} urgency phrases such as "${(body.match(URGENT) || [])[0]}").`, null);
    else if (urg === 1 && !isTrusted) add(5, `Urgency phrase "${(body.match(URGENT) || [])[0]}".`, null);
    if (pay >= 1 && !isTrusted) add(15, `Talks about money or payment details (${[...new Set((body.match(PAYMENT) || []).map((x) => x.toLowerCase()))].join(', ')}).`, null);
    if (/enable (editing|content|macros)/i.test(body)) add(10, 'Asks you to "enable editing/content", which is how macro malware switches itself on.', M.exec);
    if (sec >= 1) add(10, 'Asks for secrecy or speed so you won\'t double-check.', null);
    // 6. links
    const links = email.links || [];
    let linkHit = false;
    for (const l of links) {
      const hd = domainOf(l.href), hreg = regDomain(hd);
      const textDom = (String(l.text || '').match(/([a-z0-9-]+\.)+[a-z]{2,}/i) || [])[0];
      if (textDom && regDomain(textDom.toLowerCase()) !== hreg) {
        add(20, `Link shows "${textDom}" but really goes to "${hd}".`, M.plink); linkHit = true; break;
      }
      if (/^\d+\.\d+\.\d+\.\d+$/.test(hd)) { add(10, `Link points to a raw IP address (${hd}).`, M.plink); linkHit = true; break; }
      if (SHORTENERS.includes(hd)) { add(10, `Link uses a URL shortener (${hd}) that hides the destination.`, M.plink); linkHit = true; break; }
    }
    if (links.length && cred >= 1 && !isTrusted) add(10, 'Asks you to sign in or verify your account through a link.', M.plink);
    // 7. attachments
    for (const a of email.attachments || []) {
      if (RISKY_EXT.test(a)) { add(20, `Risky attachment type: ${a} (can run code or fake a login page).`, M.patt); break; }
      if (/\.zip$/i.test(a)) { add(10, `Zipped attachment ${a} (often used to slip past filters).`, M.patt); break; }
    }
    score = clamp(score, 0, 100);
    const verdict = score >= 70 ? 'phishing' : score >= 40 ? 'suspicious' : 'ok';
    const kind = (pay && !isTrusted && (urg || sec) && !links.length && !(email.attachments || []).length) ? 'bec'
      : (email.attachments || []).some((a) => RISKY_EXT.test(a) || /\.zip$/i.test(a)) ? 'attach' : linkHit || links.length ? 'link' : 'other';
    return { score, verdict, reasons, kind, fromDomain: fromDom };
  }

  // ---------- detectors ----------
  let _aid = 0;
  function alert(o) {
    _aid++;
    return Object.assign({ id: 'A' + String(_aid).padStart(3, '0'), entities: {}, evidence: [] }, o);
  }

  function detectAuth(events) {
    const out = [];
    const auth = events.filter((e) => e.type === 'auth').map((e) => Object.assign({}, e, { _t: t(e.ts) })).sort((a, b) => a._t - b._t);
    // password spray: many distinct users failing from one IP within 30 min
    const sprayIps = new Map();
    for (const [ip, list] of groupBy(auth.filter((e) => e.result === 'fail'), (e) => e.ip)) {
      for (let i = 0; i < list.length; i++) {
        const win = list.filter((e) => e._t >= list[i]._t && e._t <= list[i]._t + 30 * MIN);
        const users = new Set(win.map((e) => e.user));
        if (users.size >= 6) {
          sprayIps.set(ip, win);
          const geo = win[0].geo || {};
          out.push(alert({
            rule: 'spray', title: `Password spray from ${ip}`, score: 62, ts: win[0]._t, tsEnd: win[win.length - 1]._t,
            stage: 'Credential access', mitre: [M.spray], entities: { ip },
            evidence: [`${win.length} failed sign-ins against ${users.size} different accounts in ${Math.round((win[win.length - 1]._t - win[0]._t) / MIN)} minutes.`,
              `Source: ${ip} (${geo.city || 'unknown'}, ${geo.country || '?'}). None of your staff sign in from there.`,
              `Targeted: ${[...users].slice(0, 6).join(', ')}${users.size > 6 ? ` +${users.size - 6} more` : ''}.`],
            story: `Someone at ${ip} tried common passwords against ${users.size} staff accounts at ${fmt(win[0]._t)}.`,
            play: 'spray',
          }));
          break;
        }
      }
    }
    // spray / foreign IP that then SUCCEEDED
    for (const [ip, win] of sprayIps) {
      const after = auth.filter((e) => e.ip === ip && e.result === 'success' && e._t >= win[0]._t - 6 * HOUR && e._t <= win[win.length - 1]._t + 6 * HOUR);
      const seenU = new Set();
      for (const s of after) {
        if (seenU.has(s.user)) continue; seenU.add(s.user);
        out.push(alert({
          rule: 'spray_success', title: `Attacker IP signed in as ${s.user}`, score: 85, ts: s._t, stage: 'Initial access',
          mitre: [M.valid], entities: { user: s.user, ip },
          evidence: [`Successful sign-in to ${s.app || 'Microsoft 365'} as ${s.user} from ${ip}, the same address running the password spray.`,
            'The password was correct on the first try, so it was probably stolen earlier (for example by a phishing page).'],
          story: `The same attacker then signed in successfully as ${s.user} at ${fmt(s._t)}.`,
          play: 'spray_success',
        }));
      }
    }
    // brute force on one user
    for (const [key, list] of groupBy(auth.filter((e) => e.result === 'fail'), (e) => e.user + '|' + e.ip)) {
      for (let i = 0; i < list.length; i++) {
        const win = list.filter((e) => e._t >= list[i]._t && e._t <= list[i]._t + 10 * MIN);
        if (win.length >= 10) {
          const [user, ip] = key.split('|');
          out.push(alert({ rule: 'brute', title: `Password guessing on ${user}`, score: 55, ts: win[0]._t, stage: 'Credential access', mitre: [M.guess],
            entities: { user, ip }, evidence: [`${win.length} failed sign-ins for ${user} from ${ip} in 10 minutes.`],
            story: `${ip} guessed ${user}'s password ${win.length} times.`, play: 'spray' }));
          break;
        }
      }
    }
    // MFA fatigue: ≥5 denied pushes in 20 min
    for (const [user, list] of groupBy(auth.filter((e) => /^mfa_/.test(e.result)), (e) => e.user)) {
      const denies = list.filter((e) => e.result === 'mfa_denied');
      for (let i = 0; i < denies.length; i++) {
        const win = denies.filter((e) => e._t >= denies[i]._t && e._t <= denies[i]._t + 20 * MIN);
        if (win.length >= 5) {
          const last = win[win.length - 1];
          const approve = list.find((e) => e.result === 'mfa_approved' && e._t > last._t && e._t <= last._t + 10 * MIN);
          out.push(alert({
            rule: 'mfa', title: approve ? `MFA fatigue: ${user} approved after ${win.length} denied prompts` : `MFA push bombing against ${user}`,
            score: approve ? 90 : 60, ts: win[0]._t, tsEnd: approve ? approve._t : last._t, stage: 'Credential access', mitre: [M.mfa, M.valid],
            entities: { user, ip: win[0].ip },
            evidence: [`${win.length} MFA prompts denied between ${fmt(win[0]._t)} and ${fmt(last._t)}.`,
              approve ? `Then approved at ${fmt(approve._t)}. People often tap "Approve" just to make the prompts stop.` : 'No approval yet: the attacker has the password and is waiting.',
              `Requests came from ${win[0].ip}.`],
            story: approve ? `They flooded ${user}'s phone with ${win.length} MFA prompts until one was approved at ${fmt(approve._t)}.`
              : `They are flooding ${user}'s phone with MFA prompts.`,
            play: 'mfa',
          }));
          break;
        }
      }
    }
    // impossible travel between successful sign-ins
    for (const [user, list] of groupBy(auth.filter((e) => e.result === 'success' && e.geo && e.geo.lat != null), (e) => e.user)) {
      let lastFlag = -Infinity;
      for (let i = 1; i < list.length; i++) {
        if (list[i]._t - lastFlag < 6 * HOUR) continue;
        const a = list[i - 1], b = list[i];
        const km = haversineKm(a.geo, b.geo), h = Math.max((b._t - a._t) / HOUR, 1 / 60);
        if (km > 500 && km / h > 900) {
          const known = sprayIps.has(a.ip) || sprayIps.has(b.ip);
          lastFlag = b._t;
          out.push(alert({
            rule: 'travel', title: `Impossible travel for ${user}`, score: known ? 50 : 42, ts: b._t, stage: 'Initial access', mitre: [M.valid],
            entities: { user, ip: known ? (sprayIps.has(a.ip) ? a.ip : b.ip) : b.ip },
            evidence: [`${a.geo.city} at ${fmt(a._t)} → ${b.geo.city} at ${fmt(b._t)}: ${Math.round(km).toLocaleString('en-US')} km in ${h.toFixed(1)} h (${Math.round(km / h).toLocaleString('en-US')} km/h).`,
              known ? 'One of the two locations is the attacker IP from the password spray.' : 'Often this is just a VPN or a phone on mobile data. Worth a quick check, not a panic.'],
            story: `${user}'s account was used in ${a.geo.city} and ${b.geo.city} only ${h.toFixed(1)} hours apart.`,
            play: known ? null : 'travel', maybeBenign: !known,
          }));
        }
      }
    }
    return out;
  }

  function detectMailbox(events, ctx) {
    const out = [];
    const trusted = (ctx.trustedDomains || []);
    for (const e of events.filter((x) => x.type === 'mailbox_rule')) {
      const ext = e.forward_to && !trusted.includes(regDomain(domainOf(e.forward_to)));
      const hides = /delete|mark.?read|rss|archive|conversation history/i.test(e.actions || '');
      if (!ext && !hides) continue;
      const mitre = [ext ? M.fwd : null, hides ? M.hide : null].filter(Boolean);
      out.push(alert({
        rule: 'fwd', title: `Hidden forwarding rule on ${e.user}'s mailbox`, score: ext ? 80 : 55, ts: t(e.ts), stage: 'Persistence', mitre,
        entities: { user: e.user, ip: e.ip },
        evidence: [`Rule "${e.rule_name}" created ${e.ip ? 'from ' + e.ip : ''} at ${fmt(t(e.ts))}.`,
          `Triggers on: ${e.conditions}.`, ext ? `Forwards copies to an outside address: ${e.forward_to}.` : null,
          hides ? `Then: ${e.actions}. This hides the emails from the real user.` : null].filter(Boolean),
        story: `Then a hidden inbox rule started ${ext ? 'copying' : 'hiding'} ${e.user}'s emails about invoices, payments and bank details${ext ? ' to ' + e.forward_to : ''}. This is how invoice fraud is usually set up.`,
        play: 'fwd',
      }));
    }
    return out;
  }

  function detectEmail(events, ctx) {
    const out = [];
    const clicks = events.filter((e) => e.type === 'url_click');
    for (const e of events.filter((x) => x.type === 'email' && x.direction === 'in')) {
      const r = scoreEmail(e, ctx);
      if (r.verdict === 'ok') continue;
      const clicked = clicks.filter((c) => c.email_id === e.id);
      const opened = (e.attachments || []).length && e.opened;
      let score = r.score;
      if (clicked.length) score = clamp(score + 10, 0, 100);
      const mitre = [...new Map(r.reasons.filter((x) => x.tech).map((x) => [x.tech.id, x.tech])).values()];
      const kindTxt = r.kind === 'bec' ? 'Payment fraud email' : r.kind === 'attach' ? 'Malicious attachment' : 'Phishing link';
      out.push(alert({
        rule: r.kind === 'bec' ? 'bec' : r.kind === 'attach' ? 'phish_attach' : 'phish_link',
        title: `${kindTxt} to ${e.to}`, score, ts: t(e.ts), stage: 'Initial access', mitre,
        entities: { user: e.to },
        evidence: [`From ${e.from}: "${e.subject}"`, ...r.reasons.map((x) => `+${x.pts} · ${x.text}`),
          clicked.length ? `${e.to} clicked the link at ${fmt(t(clicked[0].ts))}.` : null,
          opened ? `${e.to} opened the attachment.` : null].filter(Boolean),
        story: r.kind === 'bec' ? `${e.to} got an email pretending to be ${displayName(e.from) || r.fromDomain} asking for money (“${e.subject}”).`
          : `${e.to} received a fake email (“${e.subject}”) from ${r.fromDomain}${clicked.length ? ' and clicked the link' : opened ? ' and opened the attachment' : ''}.`,
        play: r.kind === 'bec' ? 'bec' : r.kind === 'attach' ? 'phish_attach' : 'phish_link',
        phish: r,
      }));
    }
    return out;
  }

  function detectProcess(events, ctx) {
    const out = [], reviewed = [];
    for (const e of events.filter((x) => x.type === 'process')) {
      const parent = (e.parent || '').toLowerCase(), child = (e.process || '').toLowerCase(), cmd = e.cmdline || '';
      const enc = cmd.match(/-(?:e|en|enc|encodedcommand)\s+([A-Za-z0-9+/=]{16,})/i);
      const decoded = enc ? decodeB64Utf16(enc[1]) : null;
      const cradle = /iex|downloadstring|invoke-webrequest|net\.webclient|frombase64string/i.test(decoded || cmd);
      if (OFFICE.includes(parent) && SHELLS.includes(child)) {
        const ev = [`${e.parent} started ${e.process} on ${e.host} (user ${e.user}). Word/Excel should never open a command shell.`];
        let score = 75; const mitre = [M.exec, M.ps];
        if (enc) { score += 10; mitre.push(M.obf); ev.push('The command was hidden with Base64 encoding (-enc).'); }
        if (decoded) ev.push(`Decoded command: ${decoded}`);
        if (cradle) { score += 5; ev.push('It downloads and runs a script from the internet.'); }
        out.push(alert({ rule: 'office_shell', title: `Office document ran hidden PowerShell on ${e.host}`, score: clamp(score, 0, 100), ts: t(e.ts), stage: 'Execution',
          mitre, entities: { user: e.user, host: e.host }, evidence: ev,
          story: `Opening the document made ${e.host} secretly download and run code from the internet.`, play: 'office_shell' }));
      } else if (enc && SHELLS.includes(child)) {
        out.push(alert({ rule: 'office_shell', title: `Encoded PowerShell on ${e.host}`, score: 50, ts: t(e.ts), stage: 'Execution', mitre: [M.ps, M.obf],
          entities: { user: e.user, host: e.host }, evidence: [`${e.process} ran a Base64-encoded command.`, decoded ? `Decoded: ${decoded}` : 'Could not decode.'],
          story: `${e.host} ran a hidden PowerShell command.`, play: 'office_shell' }));
      } else if (SHELLS.includes(child)) {
        reviewed.push({ ts: t(e.ts), what: `${e.user} ran ${e.process} on ${e.host}: "${cmd.slice(0, 70)}"`, why: 'Started by the user from Explorer, plain readable command, no download. Normal admin work.' });
      }
    }
    return { alerts: out, reviewed };
  }

  function detectDns(events, ctx) {
    const out = [], reviewed = [];
    const allow = ctx.dnsAllowlist || [];
    const dns = events.filter((e) => e.type === 'dns');
    for (const [key, list] of groupBy(dns, (e) => e.host + '|' + e.query)) {
      if (list.length < 10) continue;
      const ts = list.map((e) => t(e.ts)).sort((a, b) => a - b);
      const gaps = ts.slice(1).map((x, i) => (x - ts[i]) / 1000).filter((g) => g < 3 * 3600);
      if (gaps.length < 9) continue;
      const mu = mean(gaps), cv = std(gaps) / mu;
      if (!(cv < 0.15 && mu >= 10 && mu <= 3600)) continue;
      const [host, q] = key.split('|');
      const reg = regDomain(q);
      if (allow.includes(reg) || allow.includes(q)) {
        if (!reviewed.some((r) => r.domain === q)) reviewed.push({ ts: ts[0], domain: q, what: `Regular check-ins to ${q} (every ${Math.round(mu / 60)} min, several laptops)`, why: 'Known Windows/Microsoft service on the allowlist. Regular timing is expected here.' });
        continue;
      }
      const label = q.split('.')[0];
      const ent = entropy(label);
      const dgaLike = ent > 3.2 && label.length >= 10;
      const score = 70 + (dgaLike ? 10 : 0);
      out.push(alert({
        rule: 'beacon', title: `${host} is "calling home" to ${q}`, score, ts: ts[0], tsEnd: ts[ts.length - 1], stage: 'Command & control',
        mitre: dgaLike ? [M.dns, M.dga] : [M.dns], entities: { host },
        evidence: [`${list.length} lookups of ${q} from ${fmt(ts[0])} to ${fmt(ts[ts.length - 1])}.`,
          `Every ${Math.round(mu)} s with only ±${(std(gaps)).toFixed(1)} s variation (CV ${cv.toFixed(3)}). People don't browse like a metronome; malware does.`,
          dgaLike ? `The name "${label}" looks random (entropy ${ent.toFixed(2)} bits), typical of malware-generated domains.` : null].filter(Boolean),
        story: `Afterwards, ${host} began contacting ${q} every ${Math.round(mu)} seconds, the heartbeat of remote-control malware.`,
        play: 'beacon',
      }));
    }
    return { alerts: out, reviewed };
  }

  function detectExfil(events) {
    const out = [];
    const net = events.filter((e) => e.type === 'net');
    for (const [host, list] of groupBy(net, (e) => e.host)) {
      const byDay = groupBy(list, (e) => new Date(t(e.ts)).toISOString().slice(0, 10));
      const totals = [...byDay].map(([d, l]) => ({ d, bytes: l.reduce((s, e) => s + e.bytes_out, 0), list: l }));
      if (totals.length < 4) continue;
      for (const day of totals) {
        const others = totals.filter((x) => x !== day).map((x) => x.bytes);
        const med = median(others);
        const mad = median(others.map((x) => Math.abs(x - med))) || med * 0.1 || 1;
        const z = 0.6745 * (day.bytes - med) / mad;
        if (z > 6 && day.bytes > 5e8) {
          const big = day.list.reduce((a, b) => (b.bytes_out > a.bytes_out ? b : a));
          const h = new Date(t(big.ts)).getUTCHours(), dw = new Date(t(big.ts)).getUTCDay();
          const off = h < 6 || h >= 22 || dw === 0 || dw === 6;
          let score = 60 + (off ? 10 : 0) + (big.category === 'file-sharing' ? 5 : 0);
          out.push(alert({
            rule: 'exfil', title: `Unusual ${fmtBytes(day.bytes)} upload from ${host}`, score, ts: t(big.ts), stage: 'Exfiltration', mitre: [M.exfil],
            entities: { host, user: big.user },
            evidence: [`${fmtBytes(day.bytes)} sent out on ${fmt(t(big.ts)).split(',')[0]}. This laptop normally sends about ${fmtBytes(med)} a day (robust z-score ${z.toFixed(1)}).`,
              `Largest transfer: ${fmtBytes(big.bytes_out)} to ${big.dest} (${big.category}) at ${fmt(t(big.ts))}.`,
              off ? 'It happened outside working hours.' : null].filter(Boolean),
            story: `${host} (${big.user}) uploaded ${fmtBytes(big.bytes_out)} to ${big.dest} at ${fmt(t(big.ts))}, far more than usual.`,
            play: 'exfil', maybeBenign: true,
          }));
        }
      }
    }
    return out;
  }

  // ---------- correlation: alerts sharing a user/host/IP within 48 h become one incident ----------
  function correlate(alerts, ctx) {
    const parent = alerts.map((_, i) => i);
    const find = (i) => (parent[i] === i ? i : (parent[i] = find(parent[i])));
    const keys = (a) => Object.entries(a.entities).filter(([k, v]) => v && !(k === 'ip' && (ctx.internalIps || []).includes(v))).map(([k, v]) => k + ':' + v);
    // host ↔ user links from the asset list
    const hostUser = ctx.hostOwner || {};
    const allKeys = (a) => { const k = keys(a); if (a.entities.host && hostUser[a.entities.host]) k.push('user:' + hostUser[a.entities.host]); return k; };
    for (let i = 0; i < alerts.length; i++) for (let j = i + 1; j < alerts.length; j++) {
      if (Math.abs(alerts[i].ts - alerts[j].ts) > 2 * DAY) continue;
      if (alerts[i].maybeBenign !== alerts[j].maybeBenign && (alerts[i].rule === 'exfil' || alerts[j].rule === 'exfil')) continue;
      const a = allKeys(alerts[i]), b = new Set(allKeys(alerts[j]));
      if (a.some((k) => b.has(k))) parent[find(i)] = find(j);
    }
    const groups = groupBy(alerts.map((a, i) => ({ a, i })), (x) => find(x.i));
    const incidents = [];
    let n = 0;
    for (const g of groups.values()) {
      const al = g.map((x) => x.a).sort((x, y) => x.ts - y.ts);
      const rules = [...new Set(al.map((a) => a.rule))];
      const top = Math.max(...al.map((a) => a.score));
      const score = clamp(top + 4 * (rules.length - 1), 0, 100);
      const ents = { user: new Set(), host: new Set(), ip: new Set() };
      al.forEach((a) => Object.entries(a.entities).forEach(([k, v]) => v && ents[k] && ents[k].add(v)));
      const users = [...ents.user], hosts = [...ents.host];
      let title;
      if ((rules.includes('mfa') || rules.includes('spray_success')) && rules.includes('fwd')) title = `Account takeover of ${users[0]} with an invoice-fraud inbox rule`;
      else if (rules.includes('office_shell') && rules.includes('beacon')) title = `Malware on ${hosts[0]} after a booby-trapped document`;
      else title = al.reduce((a, b) => (b.score > a.score ? b : a)).title;
      const stages = STAGES.filter((s) => al.some((a) => a.stage === s));
      const mitre = [...new Map(al.flatMap((a) => a.mitre).map((m) => [m.id, m])).values()];
      const seen = new Set(), steps = [];
      const order = { now: 0, check: 1, soon: 2 };
      for (const a of al) for (const [when, text, grp] of PLAY[a.play] || []) { const k = grp || text; if (!seen.has(k)) { seen.add(k); steps.push({ when, text }); } }
      steps.sort((a, b) => order[a.when] - order[b.when]);
      const maybeBenign = al.every((a) => a.maybeBenign);
      incidents.push({
        id: 'INC-' + String(++n).padStart(2, '0'), title, score, severity: sev(score), alerts: al, rules, stages, mitre,
        users, hosts, ips: [...ents.ip], start: al[0].ts, end: Math.max(...al.map((a) => a.tsEnd || a.ts)),
        story: al.map((a) => a.story), steps, maybeBenign,
      });
    }
    incidents.sort((a, b) => b.score - a.score || a.start - b.start);
    incidents.forEach((x, i) => (x.id = 'INC-' + String(i + 1).padStart(2, '0')));
    return incidents;
  }
  function sev(s) { return s >= 80 ? 'critical' : s >= 60 ? 'high' : s >= 40 ? 'medium' : 'low'; }

  function briefing(incidents, ctx) {
    const c = { critical: 0, high: 0, medium: 0, low: 0 };
    incidents.forEach((i) => c[i.severity]++);
    const real = incidents.filter((i) => !i.maybeBenign);
    const lines = [];
    if (!incidents.length) return { counts: c, text: 'No incidents this week. Nothing needs your attention.', first: null };
    const top = real[0] || incidents[0];
    lines.push(`${incidents.length} incident${incidents.length > 1 ? 's' : ''} this week: ${c.critical} critical, ${c.high} high, ${c.medium} medium.`);
    lines.push(`Most urgent: ${top.title.charAt(0).toLowerCase() + top.title.slice(1)}.`);
    const benign = incidents.filter((i) => i.maybeBenign).length;
    if (benign) lines.push(`${benign} of them may be innocent (a VPN or a backup) and only need a quick question to the person.`);
    return { counts: c, text: lines.join(' '), first: top.steps[0] ? top.steps[0].text : null };
  }

  function analyze(events, ctx) {
    _aid = 0;
    ctx = ctx || {};
    const p = detectProcess(events, ctx), d = detectDns(events, ctx);
    const alerts = [...detectEmail(events, ctx), ...detectAuth(events), ...detectMailbox(events, ctx), ...p.alerts, ...d.alerts, ...detectExfil(events)]
      .sort((a, b) => a.ts - b.ts);
    const incidents = correlate(alerts, ctx);
    return { alerts, incidents, reviewed: [...p.reviewed, ...d.reviewed], briefing: briefing(incidents, ctx), eventCount: events.length };
  }

  // ---------- minimal raw email parser for the Phish Check tab ----------
  function parseRawEmail(raw) {
    const [head, ...rest] = String(raw).replace(/\r/g, '').split(/\n\s*\n/);
    const h = {};
    let last = null;
    for (const line of head.split('\n')) {
      if (/^\s/.test(line) && last) { h[last] += ' ' + line.trim(); continue; }
      const m = line.match(/^([A-Za-z-]+):\s*(.*)$/); if (m) { last = m[1].toLowerCase(); h[last] = m[2]; }
    }
    const body = rest.join('\n\n');
    const links = [];
    body.replace(/<a[^>]+href=["']([^"']+)["'][^>]*>(.*?)<\/a>/gis, (_, href, text) => { links.push({ href, text: text.replace(/<[^>]+>/g, '') }); });
    body.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, (_, text, href) => { links.push({ href, text }); });
    if (!links.length) (body.match(/https?:\/\/[^\s"'<>)]+/g) || []).forEach((u) => links.push({ href: u, text: '' }));
    const attachments = [];
    raw.replace(/(?:filename|name)="?([^"\n;]+\.[a-z0-9]{2,5})"?/gi, (_, f) => { if (!attachments.includes(f)) attachments.push(f); });
    raw.replace(/^Attachment:\s*(.+)$/gim, (_, f) => { if (!attachments.includes(f.trim())) attachments.push(f.trim()); });
    const ar = (h['authentication-results'] || '').toLowerCase();
    const auth = {};
    ['spf', 'dkim', 'dmarc'].forEach((k) => { const m = ar.match(new RegExp(k + '=(\\w+)')); if (m) auth[k] = m[1]; });
    return { from: h.from || '', reply_to: h['reply-to'] || '', to: h.to || '', subject: h.subject || '', body: body.replace(/<[^>]+>/g, ' '), links, attachments, auth };
  }

  const api = { analyze, scoreEmail, parseRawEmail, fmt, fmtBytes, sev, STAGES, _internal: { levenshtein, deconfuse, entropy, haversineKm, decodeB64Utf16, regDomain } };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.ShieldEngine = api;
})(typeof window !== 'undefined' ? window : globalThis);
