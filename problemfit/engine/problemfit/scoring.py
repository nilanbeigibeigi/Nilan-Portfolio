"""Turns judged matches into numbers. Pure, deterministic, explainable."""
from __future__ import annotations

import re

from .models import (
    OWNERSHIP_WEIGHT, PRIORITY_WEIGHT, CandidateProfile, CandidateReport, CompanyBrief, EvidenceUnit,
    FIT_LABELS, ProblemMatch,
)


def evidence_quality(ev: EvidenceUnit) -> float:
    """0–1: how much should we trust this line? Owned + measured = 1.0."""
    q = OWNERSHIP_WEIGHT[ev.ownership.value] * (1.0 if ev.has_metric else 0.8)
    if ev.section in ("skills", "summary"):
        q *= 0.4
    return q


def score_match(m: ProblemMatch, ev_by_id: dict[str, EvidenceUnit]) -> ProblemMatch:
    """score = level (0–4 → 0–100) scaled by the quality of the best cited evidence."""
    cited = [ev_by_id[i] for i in m.evidence_ids if i in ev_by_id]
    q = max((evidence_quality(e) for e in cited), default=0.0)
    m.score = round(m.level / 4 * 100 * (0.7 + 0.3 * q), 1)
    return m


def keyword_baseline(text: str, keywords: list[str]) -> float:
    """What a classic ATS does: % of required keywords present. Shown for contrast only."""
    if not keywords:
        return 0.0
    t = text.lower()
    hits = sum(1 for k in keywords if re.search(rf"(?<![a-z]){re.escape(k.lower())}(?![a-z])", t))
    return round(hits / len(keywords) * 100, 1)


def build_report(brief: CompanyBrief, cand: CandidateProfile, matches: list[ProblemMatch]) -> CandidateReport:
    ev_by_id = {e.id: e for e in cand.evidence}
    matches = [score_match(m, ev_by_id) for m in matches]
    pmap = {p.id: p for p in brief.problems}

    total_w = sum(PRIORITY_WEIGHT[pmap[m.problem_id].priority.value] for m in matches) or 1
    overall = sum(m.score * PRIORITY_WEIGHT[pmap[m.problem_id].priority.value] for m in matches) / total_w

    # confidence: of the evidence the score relies on, how much is owned AND measured?
    relied = [ev_by_id[i] for m in matches if m.level >= 2 for i in m.evidence_ids[:1] if i in ev_by_id]
    confidence = (sum(1 for e in relied if e.has_metric and e.ownership.value in ("led", "contributed"))
                  / len(relied)) if relied else 0.0

    strengths = [f"{FIT_LABELS[m.level]} fit on “{pmap[m.problem_id].title}”"
                 for m in sorted(matches, key=lambda m: -m.score) if m.level >= 3][:3]
    risks = [f"Little evidence for {pmap[m.problem_id].priority.value}-priority problem "
             f"“{pmap[m.problem_id].title}”"
             for m in matches if m.level <= 1 and pmap[m.problem_id].priority.value in ("critical", "high")]
    skills_only = sum(1 for e in cand.evidence if e.section == "skills")
    real = len(cand.evidence) - skills_only
    if skills_only > 2 * max(real, 1):
        risks.append("Resume is mostly a tool list — few concrete accomplishments to verify")

    kb = keyword_baseline(cand.redacted_text, brief.ats_keywords)
    solved = sum(1 for m in matches if m.level >= 3)
    summary = (f"Shows direct evidence on {solved} of {len(matches)} problems. "
               f"Keyword ATS score would be {kb:.0f}; problem-fit score is {overall:.0f}.")

    return CandidateReport(
        candidate_id=cand.candidate_id, display_label=cand.display_label, real_name=cand.real_name,
        overall=round(overall, 1), confidence=round(confidence, 2), keyword_baseline=kb,
        matches=matches, strengths=strengths, risks=risks, summary=summary, evidence=cand.evidence,
    )
