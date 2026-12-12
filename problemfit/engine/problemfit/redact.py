"""Blind-scoring redaction.

Before ANY scoring happens, we strip signals that predict bias but not ability:
name, contact info, address, graduation years (age proxy), pronouns, and school names.
The scorer never sees them. The real name is re-attached only in the final report.
"""
from __future__ import annotations

import re

PATTERNS: dict[str, re.Pattern] = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "phone": re.compile(r"(\+?\d{1,2}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}"),
    "url": re.compile(r"(https?://\S+|www\.\S+|linkedin\.com/\S+|github\.com/\S+)", re.I),
    "postal_code": re.compile(r"\b[A-Z]\d[A-Z][ -]?\d[A-Z]\d\b|\b\d{5}(-\d{4})?\b"),
    "street_address": re.compile(
        r"\b\d{1,5}\s+\w+(\s\w+)?\s(street|st|avenue|ave|road|rd|drive|dr|blvd|way|lane|ln)\b\.?", re.I
    ),
    "grad_year": re.compile(r"\b(class of|graduated|graduation)\s*:?\s*(19|20)\d{2}\b", re.I),
    "pronouns": re.compile(r"\b(he/him|she/her|they/them|he/they|she/they)\b", re.I),
}

SCHOOL = re.compile(
    r"\b(University|College|Institute|Polytechnic|Academy|School) of [A-Z][\w ]+|"
    r"\b[A-Z][\w]+( [A-Z][\w]+){0,3} (University|College|Institute of Technology|Polytechnic)\b"
)


def redact(text: str, name: str | None = None) -> tuple[str, dict[str, int]]:
    """Return (redacted_text, counts_of_what_was_removed)."""
    counts: dict[str, int] = {}
    out = text

    # contact patterns first, so "jordan.vale@x.com" is caught as an email before name redaction
    for label in ("email", "url"):
        out, n = PATTERNS[label].subn(f"[{label.upper()}]", out)
        if n:
            counts[label] = n

    if name:
        parts = [re.escape(p) for p in name.split() if len(p) > 1]
        for token in [re.escape(name)] + parts:
            out, n = re.subn(rf"\b{token}\b", "[NAME]", out, flags=re.I)
            if n:
                counts["name"] = counts.get("name", 0) + n

    for label, pat in PATTERNS.items():
        if label in ("email", "url"):
            continue
        out, n = pat.subn(f"[{label.upper()}]", out)
        if n:
            counts[label] = n

    out, n = SCHOOL.subn("[SCHOOL]", out)
    if n:
        counts["school"] = n

    return out, counts


def guess_name(text: str) -> str | None:
    """Resumes usually start with the person's name on the first non-empty line."""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        words = line.split()
        if 1 < len(words) <= 4 and all(w[:1].isupper() for w in words) and not any(c.isdigit() for c in line):
            return line
        return None
    return None
