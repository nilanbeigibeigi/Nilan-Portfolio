"""Core data models for ProblemFit.

The whole system is built around ONE idea:
    a candidate is not a bag of keywords — they are a ledger of EVIDENCE
    (things they actually did, with context and outcomes),
    and a company is not a list of skills — it is a list of PROBLEMS.

Matching = "which evidence shows this person can solve which problem, and how strongly?"
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------- company side
class Priority(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


PRIORITY_WEIGHT = {"critical": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5}


class Problem(BaseModel):
    id: str
    title: str
    description: str = Field(description="The pain, in the company's own words")
    success_looks_like: str = Field("", description="What 'solved' means in 6–12 months")
    capabilities: list[str] = Field(
        default_factory=list,
        description="Abstract capabilities needed (NOT tool names), e.g. 'process automation'",
    )
    priority: Priority = Priority.medium


class CompanyBrief(BaseModel):
    company: str
    role_title: str
    context: str = Field("", description="Size, industry, team, constraints")
    problems: list[Problem]
    ats_keywords: list[str] = Field(
        default_factory=list,
        description="Only used for the comparison baseline: what a classic keyword ATS would filter on",
    )


# -------------------------------------------------------------- candidate side
class Ownership(str, Enum):
    led = "led"            # designed / built / owned it
    contributed = "contributed"  # meaningful part of a team effort
    assisted = "assisted"  # helped, supported, participated
    unclear = "unclear"


OWNERSHIP_WEIGHT = {"led": 1.0, "contributed": 0.8, "assisted": 0.55, "unclear": 0.65}


class EvidenceUnit(BaseModel):
    id: str
    source_text: str = Field(description="Verbatim line from the resume — every claim stays traceable")
    action: str = Field("", description="What the person did")
    context: str = Field("", description="Where / for whom / at what scale")
    outcome: str = Field("", description="Result, if stated")
    has_metric: bool = False
    ownership: Ownership = Ownership.unclear
    section: str = Field("experience", description="experience | project | education | skills | summary | other")
    capabilities: list[str] = Field(default_factory=list)


class CandidateProfile(BaseModel):
    candidate_id: str
    display_label: str = Field(description="Anonymous label shown during scoring, e.g. 'Candidate C'")
    real_name: Optional[str] = Field(None, description="Revealed only after scoring")
    redacted_text: str
    evidence: list[EvidenceUnit]
    redactions: dict[str, int] = Field(default_factory=dict, description="What PII was removed (counts)")


# ---------------------------------------------------------------- match output
class FitLevel(int, Enum):
    none = 0          # no relevant evidence
    adjacent = 1      # related area, but different problem
    transferable = 2  # solved a structurally similar problem in another domain
    direct = 3        # solved essentially this problem
    proven = 4        # solved this problem with a measured outcome and real ownership


FIT_LABELS = {0: "No evidence", 1: "Adjacent", 2: "Transferable", 3: "Direct", 4: "Proven"}


class ProblemMatch(BaseModel):
    problem_id: str
    level: int = Field(ge=0, le=4)
    score: float = Field(ge=0, le=100, description="Level adjusted by evidence quality")
    evidence_ids: list[str] = Field(default_factory=list)
    reasoning: str = ""
    gap: str = Field("", description="What is missing or unproven")
    interview_probe: str = Field("", description="A question to verify this in an interview")


class CandidateReport(BaseModel):
    candidate_id: str
    display_label: str
    real_name: Optional[str] = None
    overall: float = Field(description="Priority-weighted problem-fit score, 0–100")
    confidence: float = Field(description="How much of the score rests on concrete, measured, owned evidence (0–1)")
    keyword_baseline: float = Field(description="What a classic keyword ATS would have scored (0–100)")
    matches: list[ProblemMatch]
    strengths: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    summary: str = ""
    evidence: list[EvidenceUnit] = Field(default_factory=list)


class RunResult(BaseModel):
    brief: CompanyBrief
    provider: str
    reports: list[CandidateReport]
    audit: list[str] = Field(default_factory=list, description="Human-readable log of what the system did")
