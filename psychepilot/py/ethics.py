"""Ethics guardrail: catches dark patterns and risky claims before copy ships.

Rule-based on purpose: it is fast, explainable, auditable and costs nothing,
so it runs on every asset even when no LLM is configured.
Not legal advice: always check local advertising law (e.g. Canada's
Competition Act and CASL for email, the FTC Act in the US).
"""
import re

SEVERITY_COST = {"high": 25, "medium": 12, "low": 5}

RULES = [
    {
        "id": "absolute_guarantee",
        "pattern": r"\b(guarantee[sd]?|100% (results|success)|risk[- ]free|no risk)\b",
        "severity": "high",
        "why": "Absolute promises are often misleading and can break advertising law.",
        "fix": "State what is actually true (e.g. a real refund policy).",
    },
    {
        "id": "fake_urgency",
        "pattern": r"\b(act now|last chance|only today|hurry|ends tonight|before it'?s too late)\b",
        "severity": "medium",
        "why": "Urgency without a real deadline is a manipulative dark pattern.",
        "fix": "Remove it, or name the real deadline and why it exists.",
        "allowed_if": "real_constraint",
    },
    {
        "id": "fake_scarcity",
        "pattern": r"\b(only \d+ left|almost sold out|selling fast|limited spots?)\b",
        "severity": "medium",
        "why": "Scarcity claims must be true and verifiable.",
        "fix": "Only mention limits you can prove.",
        "allowed_if": "real_constraint",
    },
    {
        "id": "confirmshaming",
        "pattern": r"no thanks,? i (don'?t|do not) (want|like|care)",
        "severity": "high",
        "why": "Guilt-tripping people who decline damages trust.",
        "fix": "Use a neutral decline option like 'No thanks'.",
    },
    {
        "id": "shaming",
        "pattern": r"\b(stupid|losers?|idiots?|pathetic|you'?ll regret)\b",
        "severity": "high",
        "why": "Insulting or shaming the audience is manipulative.",
        "fix": "Speak to the benefit instead of attacking the reader.",
    },
    {
        "id": "fear_exploitation",
        "pattern": r"\b(terrifying|disaster awaits|lose everything|dangerous to wait)\b",
        "severity": "medium",
        "why": "Exaggerated fear pushes people into bad decisions.",
        "fix": "Name the real, specific cost of the problem calmly.",
    },
    {
        "id": "health_claim",
        "pattern": r"\b(cures?d?|heals?|treats? (anxiety|depression|disease)|lose \d+ ?(lbs|pounds|kg))\b",
        "severity": "high",
        "why": "Health outcome claims need evidence and are heavily regulated.",
        "fix": "Describe the experience, not a medical result.",
    },
    {
        "id": "hidden_terms",
        "pattern": r"(\bfree\*|\bterms apply\b|\bconditions apply\b)",
        "severity": "low",
        "why": "Hidden conditions erode trust.",
        "fix": "State the key condition in plain words next to the offer.",
    },
    {
        "id": "unverified_number",
        "pattern": r"\b\d{1,3}(?:,\d{3})+\+?\s*(?:customers|users|clients|people|members)\b|\b\d+%\s*(?:of|more|less|better|faster|off)\b",
        "severity": "medium",
        "why": "Numbers must come from real data.",
        "fix": "Use only numbers listed in the brief's facts.",
        "allowed_if": "number_in_facts",
    },
]

# Safe rewrites used when no LLM is available.
SAFE_REWRITES = [
    (r"\bguaranteed\b", "designed"),
    (r"\bguarantee\b", "aim"),
    (r"\brisk[- ]free\b", "with a clear refund policy"),
    (r"\bact now\b", "when you're ready"),
    (r"\bhurry\b", "take a look"),
    (r"\blast chance\b", "a good time"),
    (r"no thanks,? i (don'?t|do not) (want|like|care)[^.!]*", "No thanks"),
]


def _allowed(rule, match_text, brief):
    cond = rule.get("allowed_if")
    if cond == "real_constraint":
        return bool(brief.get("real_constraint"))
    if cond == "number_in_facts":
        digits = re.sub(r"[^\d]", "", match_text)
        fact_numbers = {re.sub(r"[^\d]", "", n) for n in re.findall(r"\d[\d,]*", " ".join(brief.get("facts", [])))}
        return bool(digits) and digits in fact_numbers
    return False


def check_text(text, brief=None):
    brief = brief or {}
    issues = []
    for rule in RULES:
        for m in re.finditer(rule["pattern"], text, flags=re.IGNORECASE):
            if _allowed(rule, m.group(0), brief):
                continue
            issues.append({
                "rule": rule["id"],
                "match": m.group(0),
                "severity": rule["severity"],
                "why": rule["why"],
                "fix": rule["fix"],
            })
    score = max(0, 100 - sum(SEVERITY_COST[i["severity"]] for i in issues))
    return {"score": score, "passed": score >= 75 and not any(i["severity"] == "high" for i in issues), "issues": issues}


def safe_rewrite(text):
    for pattern, repl in SAFE_REWRITES:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)
    return text
