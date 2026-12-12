"""Command line:  python -m problemfit.cli demo [--provider offline|claude|ollama] [--json out.json]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .models import FIT_LABELS, CompanyBrief
from .pipeline import ResumeInput, run
from .providers import get_provider

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_demo() -> tuple[CompanyBrief, list[ResumeInput]]:
    brief = CompanyBrief.model_validate_json((DATA / "brief_quillbay.json").read_text())
    resumes = [ResumeInput(text=p.read_text(), filename=p.name) for p in sorted((DATA / "resumes").glob("*.txt"))]
    return brief, resumes


def main() -> None:
    ap = argparse.ArgumentParser(prog="problemfit")
    ap.add_argument("command", choices=["demo"])
    ap.add_argument("--provider", default=None)
    ap.add_argument("--json", default=None, help="write full result to this file")
    a = ap.parse_args()

    brief, resumes = load_demo()
    res = run(brief, resumes, get_provider(a.provider))

    print(f"\n{brief.company} — {brief.role_title}   [provider: {res.provider}]\n")
    print(f"{'#':<3}{'Candidate':<24}{'ProblemFit':>11}{'Keyword ATS':>13}{'Confidence':>12}   Per-problem levels")
    ats_rank = {r.candidate_id: i + 1 for i, r in enumerate(sorted(res.reports, key=lambda r: -r.keyword_baseline))}
    for i, r in enumerate(res.reports, 1):
        lv = "  ".join(f"{m.problem_id}:{FIT_LABELS[m.level][:5]}" for m in r.matches)
        print(f"{i:<3}{(r.real_name or r.display_label):<24}{r.overall:>11.1f}{r.keyword_baseline:>9.1f} (#{ats_rank[r.candidate_id]})"
              f"{r.confidence:>10.0%}   {lv}")
    print("\n" + "\n".join("· " + line for line in res.audit))
    if a.json:
        Path(a.json).write_text(res.model_dump_json(indent=2))
        print(f"\nWrote {a.json}")


if __name__ == "__main__":
    main()
