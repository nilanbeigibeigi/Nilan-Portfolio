# ShieldDesk

**Security triage for small businesses, in plain English.**
Live demo: https://nilanbeigibeigi.github.io/Nilan-Portfolio/shielddesk/

A 14-person company does not have a security team. When something goes wrong, the signs are spread across sign-in logs, email, laptops and network traffic. Nobody connects them until the money is gone.

ShieldDesk does the first pass a security analyst would do:

1. **Collect** a week of sign-ins, emails, link clicks, inbox rules, process starts, DNS lookups and uploads.
2. **Detect** with 12 explainable rules. Every alert carries its evidence and a MITRE ATT&CK technique.
3. **Correlate** alerts that share a person, laptop or IP within 48 hours into one incident with a risk score.
4. **Explain** each incident as a short story, plus a do-this-now checklist written for an owner, not an analyst.

It also has a **Phish check** tab where you paste any email with headers and see every warning sign with its points.

## What the demo finds

The demo company, *Harbourline Supply Co.*, is fictional. All 3,281 log events are synthetic (seeded, the same on every load).

| Incident | Chain ShieldDesk connected |
|---|---|
| Critical: account takeover | Look-alike vendor email → link clicked → overnight password spray → attacker signs in → 11 MFA prompts until one is approved → hidden rule forwarding invoice emails outside |
| Critical: malware | `.docm` attachment → Word starts hidden PowerShell (Base64 decoded and shown) → laptop beacons to a random-looking domain every 60 s |
| High: unusual upload | 4.6 GB to a file-sharing site at 2 am Sunday vs. a robust baseline. Flagged *may be innocent* |
| High: CEO fraud | Owner's name on a free-mail address asking for a secret wire transfer |
| Medium: impossible travel | Burnaby → Montreal in 38 min. Flagged *may be innocent* (VPN) |

It also shows what it **checked and did not flag**: an admin's normal PowerShell, and Windows time sync, which is very regular but on the allowlist. Avoiding false alarms matters as much as catching attacks.

## How the detections work

| Detection | Method |
|---|---|
| Phishing | Look-alike domains (homoglyph normalisation + Levenshtein ≤ 2), borrowed brand names, staff display names on outside addresses, reply-to mismatch, DMARC/SPF, link text ≠ link target, risky attachments, urgency/secrecy/payment language. Additive and fully explained |
| Password spray / guessing | ≥ 6 accounts failing from one IP in 30 min / ≥ 10 failures on one account in 10 min |
| MFA fatigue | ≥ 5 denied prompts in 20 min, then an approval |
| Impossible travel | Haversine distance > 500 km at > 900 km/h |
| Inbox rules | External forwarding and hide/delete/mark-read actions |
| Office → shell | Office parent starting PowerShell/cmd; Base64 UTF-16 command decoding; download-cradle detection |
| Beaconing | Coefficient of variation of query intervals < 0.15; Shannon entropy of the label for DGA-like names |
| Exfiltration | Daily upload volume, robust z-score (median/MAD) > 6 and > 500 MB; off-hours and file-sharing raise the score |

Severity = worst alert score + 4 per extra kind of evidence. 80+ critical, 60+ high, 40+ medium.

## Run it

No build step and no dependencies. Open `index.html`, or:

```bash
python -m http.server 8000   # then open http://localhost:8000
node tests/engine.test.js    # 13 tests
```

You can load your own logs as a JSON array of events with the same fields as the "Download JSON" export.

## Files

- `engine.js`: detection, correlation, playbooks, phishing scorer (pure functions, works in browser and Node)
- `data.js`: synthetic week of logs for the fictional company
- `app.js`, `index.html`: the interface
- `tests/engine.test.js`: scenario and false-positive tests

## Honest limits

ShieldDesk is a rule-based triage layer, not a replacement for endpoint protection (EDR) or a SIEM. The rules are explainable on purpose, so a business owner can see exactly why a decision was made. Thresholds are tuned for this demo and would need tuning on real logs.

## Privacy and data

Everything runs in the browser. Nothing is uploaded. All names, domains (`.example`) and IPs (RFC 5737 / RFC 2544 documentation ranges) are invented.

Built by **Nilan Beigi** · Vanilla JavaScript
