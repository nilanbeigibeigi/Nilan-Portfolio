"""A shared capability taxonomy.

Keyword ATS asks: "does the word 'Power BI' appear?"
ProblemFit asks: "has this person done the KIND of work this problem needs?"

Capabilities are abstract (what you can DO), not tools (what you have USED).
Both the LLM provider and the offline provider map text onto this taxonomy, so
problems and evidence meet in the same language.

The cue lists are only used by the offline provider (no LLM available). They describe
SITUATIONS and ACTIONS, not tool names — on purpose.
"""
from __future__ import annotations

import re

CAPABILITIES: dict[str, dict] = {
    "process_automation": {
        "label": "Process automation",
        "cues": ["automat", "script", "macro", "vba", "workflow", "pipeline", "n8n", "zapier",
                 "eliminat", "manual", "repetitive", "by hand", "copy-past", "re-key", "rekey",
                 "hours a day", "hours per day", "hours/day", "hours each", "time-consuming"],
    },
    "data_reconciliation": {
        "label": "Data reconciliation & quality",
        "cues": ["reconcil", "mismatch", "discrepanc", "duplicate", "data quality", "clean",
                 "single source", "consolidat", "merge", "spreadsheets", "errors", "error rate",
                 "audit", "match", "cross-check", "validation", "validat", "invoice", "timesheet", "shrink", "stock count"],
    },
    "operations_domain": {
        "label": "Operations / logistics know-how",
        "cues": ["dispatch", "warehouse", "shipment", "deliver", "route", "fleet", "driver",
                 "inventory", "logistic", "supply chain", "freight", "carrier", "store", "shift",
                 "receiving", "fulfil", "operations", "crew", "truck", "mover", "job confirmation", "vendor"],
    },
    "customer_communication": {
        "label": "Customer communication systems",
        "cues": ["customer", "client", "notification", "proactive", "status update", "sms",
                 "email alert", "support ticket", "call volume", "inbound call", "where is my",
                 "tracking", "self-serve", "self-service", "portal", "complaint", "satisfaction"],
    },
    "decision_analytics": {
        "label": "Decision analytics & reporting",
        "cues": ["dashboard", "report", "kpi", "metric", "cost per", "margin", "profitab",
                 "visibility", "insight", "analysis", "analy", "forecast", "trend", "leadership",
                 "decision", "power bi", "sql", "excel model"],
    },
    "change_adoption": {
        "label": "Change management & adoption",
        "cues": ["train", "adopt", "onboard", "rollout", "roll out", "roll-out", "buy-in",
                 "resist", "change management", "workshop", "coach", "documentation", "sop",
                 "champion", "habit", "abandon", "were using", "using it", "using them", "guide", "new tool",
                 "new system", "new software"],
    },
    "systems_integration": {
        "label": "Systems integration",
        "cues": ["integrat", "api", "connect", "sync", "webhook", "import", "export",
                 "between systems", "two systems", "legacy", "migration", "migrat", "erp", "tms", "crm"],
    },
    "software_engineering": {
        "label": "Software building",
        "cues": ["built", "develop", "app", "web", "backend", "front-end", "frontend",
                 "deployed", "python", "javascript", "database", "fastapi", "react", "code"],
    },
    "ml_ai": {
        "label": "Machine learning / AI",
        "cues": ["machine learning", "model", "llm", "ai ", "neural", "classif", "predict",
                 "nlp", "rag", "agent", "embedding", "tensorflow", "pytorch"],
    },
    "stakeholder_leadership": {
        "label": "Leading people & stakeholders",
        "cues": ["led", "managed", "supervis", "stakeholder", "cross-functional", "negotiat",
                 "presented", "executive", "owner", "mentor", "hired", "hiring"],
    },
    "cost_reduction": {
        "label": "Cost & waste reduction",
        "cues": ["cost", "saving", "saved", "reduc", "waste", "overtime", "budget", "$",
                 "cheaper", "efficien", "spend"],
    },
}

LABELS = {k: v["label"] for k, v in CAPABILITIES.items()}


_CUE_RE: dict[str, re.Pattern] = {}


def has_cue(text_lower: str, cue: str) -> bool:
    """Cues match at the START of a word ('led' must not match 'scheduled')."""
    pat = _CUE_RE.get(cue)
    if pat is None:
        pat = _CUE_RE[cue] = re.compile(("(?<![a-z])" if cue[:1].isalnum() else "") + re.escape(cue))
    return bool(pat.search(text_lower))


def detect(text: str) -> list[str]:
    """Offline mapping of free text → capability ids (ordered by strength)."""
    t = " " + text.lower() + " "
    hits: list[tuple[str, int]] = []
    for cap, spec in CAPABILITIES.items():
        n = sum(1 for cue in spec["cues"] if has_cue(t, cue))
        if n:
            hits.append((cap, n))
    hits.sort(key=lambda x: -x[1])
    return [c for c, _ in hits]


def cue_overlap(a: str, b: str) -> float:
    """Situational similarity between two texts, 0–1, via shared capability cues.

    Used offline to tell 'transferable' from 'direct': two lines that share many
    situational cues (e.g. 'reconcile' + 'dispatch' + 'hours a day') describe a
    similar problem, even with zero shared tool names.
    """
    ta, tb = a.lower(), b.lower()
    cues = {cue for spec in CAPABILITIES.values() for cue in spec["cues"]}
    ca = {c for c in cues if has_cue(ta, c)}
    cb = {c for c in cues if has_cue(tb, c)}
    if not ca or not cb:
        return 0.0
    return len(ca & cb) / min(len(ca), len(cb))


METRIC = re.compile(
    r"(\d+(\.\d+)?\s?%|\$\s?\d|\d+\s?(hours?|hrs?|minutes?|mins?|days?|weeks?)|"
    r"\b\d{2,}\b\s?(calls|tickets|orders|drivers|trucks|staff|users|stores|locations|customers))",
    re.I,
)
