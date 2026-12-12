# 🧪 LabPilot

**Understand your lab results in plain language, know how urgent they are, and find the right care near you.**

**Live demo:** https://nilanbeigibeigi.github.io/Nilan-Portfolio/labpilot/

LabPilot is a privacy-first lab-report navigator. Upload a photo or PDF of a blood test (or try a fictional sample),
and it explains each value against the lab's own reference range, flags anything critical, tells you which type of
doctor to see, and gives you questions to bring to your doctor and pharmacist.

## Responsible-AI design (by intent)

| LabPilot does | LabPilot deliberately does NOT |
|---|---|
| Explain what each test *measures* in plain language | Diagnose diseases or conditions |
| Compare values to the lab's own printed range | Suggest, rank or name any medication |
| Flag critical values and tell people to get urgent care | Read X-rays, MRIs or microscope images (needs approved medical-imaging AI) |
| Route to family doctor first, then the likely specialist | Store or upload any health data |
| Write questions for the doctor **and pharmacist** | Replace a health professional |

Why: software that diagnoses or recommends treatment is generally regulated as a medical device (Health Canada, FDA).
LabPilot stays on the safe side of that line on purpose, and still delivers real value: understanding, urgency and access to care.

## How it works

```mermaid
flowchart LR
  A[Photo / PDF / text] -->|Tesseract.js OCR or pdf.js, on device| B[Raw text]
  B --> C[Parser: test, value, unit, lab range, lab flag]
  C --> D[Human review: user corrects OCR]
  D --> E[Engine: range check, severity, critical values]
  E --> F[Urgency level]
  E --> G[Doctor routing]
  E --> H[Doctor + pharmacist questions]
  F & G & H --> I[Care finder by location + provincial nurse line]
```

- **33 common tests**: CBC, electrolytes, kidney, liver, lipids, thyroid, blood sugar, iron/vitamins, CRP, INR
- **Unit-aware**: SI (mmol/L, g/L) and US (mg/dL, g/dL)
- **Severity**: in range → slightly out → well out of range (>50% of the range width) → critical
- **Critical values**: adult defaults from LabCorp's published Critical (Panic) Values list; a lab's own `HH`/`LL`/critical flag always wins
- **Human-in-the-loop**: scanned values are shown in an editable table before analysis
- **Privacy**: no backend, no storage, no analytics. Everything runs in the browser tab.

## Run locally

```bash
python -m http.server 8000      # then open http://localhost:8000
node --test tests/engine.test.js # 9 tests: parsing, flags, units, critical values, safety wording
```

## Tech
Vanilla JavaScript · Tesseract.js (WebAssembly OCR) · pdf.js · Node test runner · GitHub Pages

All sample reports, labs and patient names are **fictional**. Not medical advice.

Built by **Nilan Beigi**.
