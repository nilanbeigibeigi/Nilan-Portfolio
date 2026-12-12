/* FICTIONAL sample reports for demo and tests. Not real people, labs or results. */
(function (root) {
  const SAMPLES = [
    {
      id: "routine",
      title: "Routine check-up (mostly normal)",
      text: `CEDARVALE DEMO LABORATORY  -  FICTIONAL SAMPLE REPORT
Patient: Alex Sample   DOB: 1990-01-01   Collected: 2026-11-28
TEST                    RESULT   UNITS        REFERENCE RANGE   FLAG
Hemoglobin              118      g/L          120 - 160         L
White Blood Cells       6.4      x10^9/L      4.0 - 11.0
Platelets               245      x10^9/L      150 - 400
Glucose, Fasting        5.4      mmol/L       3.6 - 6.0
Hemoglobin A1c          5.6      %            4.0 - 6.0
Creatinine              78       umol/L       50 - 110
eGFR                    96       mL/min/1.73m2   >60
LDL Cholesterol         3.9      mmol/L       < 3.4             H
HDL Cholesterol         1.4      mmol/L       > 1.0
TSH                     2.1      mIU/L        0.4 - 4.0
Ferritin                14       ug/L         30 - 300          L`,
    },
    {
      id: "notable",
      title: "Several values out of range",
      text: `NORTHGATE FICTIONAL CLINICAL LAB - SAMPLE ONLY
Name: Jordan Example   Report date: 2026-12-02
Sodium                  138      mmol/L       135 - 145
Potassium               4.6      mmol/L       3.5 - 5.0
ALT                     142      U/L          7 - 40            H
AST                     96       U/L          10 - 35           H
Total Bilirubin         19       umol/L       3 - 21
TSH                     11.8     mIU/L        0.4 - 4.0         H
Free T4                 9.1      pmol/L       12 - 22           L
Triglycerides           2.6      mmol/L       < 1.7             H
Vitamin B12             160      pmol/L       150 - 700
C-Reactive Protein      4        mg/L         < 10`,
    },
    {
      id: "critical",
      title: "Critical value example",
      text: `RIVERBEND DEMO LABS (FICTIONAL)  -  NOT A REAL PATIENT
Patient: Sam Placeholder   Collected: 2026-12-10
Sodium                  136      mmol/L       135 - 145
Potassium               6.9      mmol/L       3.5 - 5.0         HH
Creatinine              310      umol/L       60 - 110          H
eGFR                    17       mL/min/1.73m2   >60            L
Urea                    24.5     mmol/L       2.5 - 8.0         H
Hemoglobin              102      g/L          130 - 175         L`,
    },
    {
      id: "us_units",
      title: "US units (mg/dL)",
      text: `LAKESHORE SAMPLE DIAGNOSTICS - FICTIONAL
Glucose                 132      mg/dL        70 - 99           H
Calcium                 9.4      mg/dL        8.6 - 10.2
Total Cholesterol       238      mg/dL        < 200             H
HDL                     38       mg/dL        > 40              L
LDL                     162      mg/dL        < 100             H
Hemoglobin              13.9     g/dL         13.5 - 17.5
Platelets               198      x10^3/uL     150 - 450`,
    },
  ];
  if (typeof module !== "undefined" && module.exports) module.exports = SAMPLES; else root.LAB_SAMPLES = SAMPLES;
})(typeof window !== "undefined" ? window : globalThis);
