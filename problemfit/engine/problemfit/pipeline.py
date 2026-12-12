"""End-to-end run: brief + resumes → ranked, explained, blind-scored reports."""
from __future__ import annotations

import hashlib
import string
from dataclasses import dataclass

from .models import CandidateProfile, CompanyBrief, RunResult
from .providers import Provider, get_provider
from .redact import guess_name, redact
from .scoring import build_report


@dataclass
class ResumeInput:
    text: str
    filename: str = ""
    name: str | None = None


def _label(i: int) -> str:
    letters = string.ascii_uppercase
    return f"Candidate {letters[i % 26]}{'' if i < 26 else i // 26}"


def run(brief: CompanyBrief, resumes: list[ResumeInput], provider: Provider | None = None,
        reveal_names: bool = True) -> RunResult:
    provider = provider or get_provider()
    audit = [f"Provider: {provider.name}", f"Problems: {len(brief.problems)}", f"Resumes: {len(resumes)}"]
    reports = []

    for i, r in enumerate(resumes):
        name = r.name or guess_name(r.text)
        redacted, counts = redact(r.text, name)
        cid = hashlib.sha1(r.text.encode()).hexdigest()[:10]
        label = _label(i)
        audit.append(f"{label}: redacted {sum(counts.values())} identifiers "
                     f"({', '.join(f'{k}×{v}' for k, v in counts.items()) or 'none'})")

        evidence = provider.extract_evidence(redacted)
        audit.append(f"{label}: {len(evidence)} evidence units extracted")
        cand = CandidateProfile(candidate_id=cid, display_label=label, real_name=name if reveal_names else None,
                                redacted_text=redacted, evidence=evidence, redactions=counts)

        matches = [provider.judge(p, evidence) for p in brief.problems]
        reports.append(build_report(brief, cand, matches))

    reports.sort(key=lambda rep: (-rep.overall, -rep.confidence))
    audit.append("Ranking = priority-weighted problem-fit score; ties broken by evidence confidence.")
    audit.append("Names were hidden from the scorer and re-attached only after ranking.")
    return RunResult(brief=brief, provider=provider.name, reports=reports, audit=audit)
