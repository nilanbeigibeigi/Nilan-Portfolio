"""Reasoning providers.

Design rule: **the LLM judges, the code scores.**
The model decides *which evidence* addresses a problem and at *what fit level* (0–4, with a
rubric). Turning that into numbers, weights and rankings is plain, auditable Python.

Providers:
  - OfflineProvider   – no API key needed. Heuristic, deterministic. Good for demos/tests.
  - AnthropicProvider – Claude via the Messages API (ANTHROPIC_API_KEY).
  - OllamaProvider    – any local model through Ollama's OpenAI-compatible endpoint.
"""
from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod

from . import capabilities as caps
from .models import CompanyBrief, EvidenceUnit, Ownership, Problem, ProblemMatch, Priority

# --------------------------------------------------------------------------- prompts
RUBRIC = """Fit levels (be strict — evidence, not vibes):
0 = No evidence. Nothing in the ledger addresses this problem.
1 = Adjacent. Related field or tool exposure, but they never solved this kind of problem.
2 = Transferable. They solved a STRUCTURALLY similar problem in a different context
    (e.g. reconciled retail inventory → could reconcile dispatch logs).
3 = Direct. They solved essentially this problem.
4 = Proven. Direct, AND they owned it (led/built), AND there is a measured outcome.
Rules:
- A skills-list or summary line (section "skills"/"summary") alone can never exceed level 1. Listing a tool or calling yourself "results-driven" is not evidence.
- "Assisted / responsible for / exposure to" is weaker than "built / led / designed"; drop one level when ownership is weak.
- Do not reward buzzwords. Reward situation + action + outcome.
- Cite only evidence ids that actually support your level."""

EXTRACT_SYSTEM = f"""You turn a resume into an EVIDENCE LEDGER for problem-based hiring.
Each evidence unit is one concrete thing the person did. Keep the verbatim source line.
Capability ids you may tag (use only these): {", ".join(caps.CAPABILITIES)}.
Return JSON: {{"evidence": [{{"source_text": str, "action": str, "context": str, "outcome": str,
"has_metric": bool, "ownership": "led"|"contributed"|"assisted"|"unclear",
"section": "experience"|"project"|"education"|"skills"|"summary"|"other", "capabilities": [str]}}]}}
Include skills-list lines as section "skills". Ignore placeholders like [NAME] or [EMAIL]."""

JUDGE_SYSTEM = f"""You are a hiring analyst who matches candidates to a company's real PROBLEMS,
not to keywords. You see one problem and one anonymous candidate's evidence ledger.
{RUBRIC}
Return JSON: {{"level": 0-4, "evidence_ids": [str], "reasoning": str (2 sentences max, cite what they did),
"gap": str (what is missing or unproven), "interview_probe": str (one sharp question to verify)}}"""

BRIEF_SYSTEM = f"""You turn a manager's messy description of what's going wrong into a structured
problem brief for hiring. Each problem = a pain the new hire must fix. Capabilities must be abstract
abilities from this list: {", ".join(caps.CAPABILITIES)}.
Return JSON: {{"problems": [{{"title": str, "description": str, "success_looks_like": str,
"capabilities": [str], "priority": "critical"|"high"|"medium"|"low"}}]}}"""


class Provider(ABC):
    name = "base"

    @abstractmethod
    def extract_evidence(self, redacted_text: str) -> list[EvidenceUnit]: ...

    @abstractmethod
    def judge(self, problem: Problem, evidence: list[EvidenceUnit]) -> ProblemMatch: ...

    @abstractmethod
    def structure_brief(self, company: str, role: str, raw: str) -> CompanyBrief: ...


# =========================================================================== offline
SECTION_HEADERS = {
    "experience": re.compile(r"^(work |professional )?experience|^employment|^work history", re.I),
    "project": re.compile(r"^(selected |personal |side )?projects?", re.I),
    "education": re.compile(r"^education|^training|^certifications?", re.I),
    "skills": re.compile(r"^(technical |core )?skills|^tools|^technologies|^competenc", re.I),
    "summary": re.compile(r"^(summary|profile|about( me)?|objective)", re.I),
    "other": re.compile(r"^(volunteer|interests|languages|awards)", re.I),
}
LED = re.compile(r"\b(built|designed|created|led|launched|owned|founded|architected|rebuilt|"
                 r"introduced|implemented|wrote|developed|automated|replaced|ran|set up|started|trained|coached|"
                 r"redesigned|created|managed)\b", re.I)
CONTRIB = re.compile(r"\b(contributed|co-?led|partnered|collaborated|worked with|improved|"
                     r"analy[sz]ed|reduced|cut|negotiated|scheduled|coordinated|handled)\b", re.I)
ASSIST = re.compile(r"\b(assisted|helped|supported|participated|responsible for|involved in|"
                    r"exposure to|familiar with|duties included)\b", re.I)
OUTCOME_SPLIT = re.compile(r"\s(?:—|–|-{1,2}|resulting in|which|so that|cutting|reducing|saving|leading to)\s", re.I)


class OfflineProvider(Provider):
    """Deterministic heuristic provider. Honest label: an approximation of the LLM judge."""

    name = "offline-heuristic"

    def extract_evidence(self, redacted_text: str) -> list[EvidenceUnit]:
        section = "other"
        units: list[EvidenceUnit] = []
        for raw in redacted_text.splitlines():
            line = raw.strip()
            if not line:
                continue
            bare = line.strip("#*:- ").strip()
            matched_header = next((s for s, p in SECTION_HEADERS.items() if p.match(bare) and len(bare) < 40), None)
            if matched_header:
                section = matched_header
                continue
            is_bullet = line[:1] in "-•*▪–"
            text = line.lstrip("-•*▪– ").strip()
            if section == "skills":
                for chunk in re.split(r"[;|]", text):
                    chunk = chunk.strip()
                    if chunk:
                        units.append(self._unit(len(units), chunk, "skills"))
                continue
            if "[EMAIL]" in text or "[PHONE]" in text:
                continue  # contact line
            if not is_bullet and (len(text.split()) < 7 or re.search(r"\b(19|20)\d{2}\b", text)):
                continue  # job titles, dates, headers
            units.append(self._unit(len(units), text, section))
        return units

    def _unit(self, i: int, text: str, section: str) -> EvidenceUnit:
        if LED.search(text[:60]):
            own = Ownership.led
        elif ASSIST.search(text):
            own = Ownership.assisted
        elif CONTRIB.search(text):
            own = Ownership.contributed
        else:
            own = Ownership.unclear
        parts = OUTCOME_SPLIT.split(text, maxsplit=1)
        return EvidenceUnit(
            id=f"E{i + 1}",
            source_text=text,
            action=parts[0][:160],
            outcome=parts[1][:160] if len(parts) > 1 else "",
            has_metric=bool(caps.METRIC.search(text)),
            ownership=own if section != "skills" else Ownership.unclear,
            section=section,
            capabilities=caps.detect(text),
        )

    def judge(self, problem: Problem, evidence: list[EvidenceUnit]) -> ProblemMatch:
        need = set(problem.capabilities) or set(caps.detect(problem.description))
        problem_text = f"{problem.title} {problem.description} {problem.success_looks_like}"
        scored = []
        for ev in evidence:
            cap_cov = len(need & set(ev.capabilities)) / max(len(need), 1)
            situ = caps.cue_overlap(ev.source_text, problem_text)
            rel = 0.7 * cap_cov + 0.3 * situ
            if ev.section in ("skills", "summary"):
                rel = min(rel, 0.2)  # self-description is a claim, not evidence
            if problem.capabilities and problem.capabilities[0] in ev.capabilities:
                rel += 0.05  # small tie-breaker toward the problem's core
            scored.append((min(rel, 1.0), ev))
        scored.sort(key=lambda x: -x[0])
        top = [(r, e) for r, e in scored[:3] if r > 0.1]

        if not top:
            return ProblemMatch(problem_id=problem.id, level=0, score=0,
                                reasoning="Nothing in the evidence ledger addresses this problem.",
                                gap=f"No evidence of {self._labels(need)}.",
                                interview_probe=self._probe(problem, None))

        best_rel, best = top[0]
        # the FIRST capability listed on a problem is its core; without it, the best you get is "transferable"
        core = problem.capabilities[0] if problem.capabilities else None
        covers_core = core is None or core in best.capabilities
        covered = set().union(*(set(e.capabilities) for r, e in top if r >= 0.3)) & need | (set(best.capabilities) & need)

        if best.section in ("skills", "summary"):
            level = 1
        elif covers_core and best_rel >= 0.6 and best.has_metric and best.ownership == Ownership.led:
            level = 4
        elif covers_core and best_rel >= 0.5:
            level = 3
        elif best_rel >= 0.3:
            level = 2
        else:
            level = 1

        if best.ownership == Ownership.assisted and level > 1:
            level -= 1  # "helped with" / "responsible for" is weaker than "built"

        missing = need - covered
        gap_bits = []
        if missing:
            gap_bits.append(f"no evidence of {self._labels(missing)}")
        if level < 4 and not best.has_metric:
            gap_bits.append("no measured outcome")
        if best.ownership in (Ownership.assisted, Ownership.unclear):
            gap_bits.append("their personal ownership is unclear")
        return ProblemMatch(
            problem_id=problem.id,
            level=level,
            score=0,  # filled in by scoring.py
            evidence_ids=[e.id for _, e in top],
            reasoning=f"Strongest evidence: “{best.source_text[:140]}” "
                      f"(covers {self._labels(set(best.capabilities) & need) or 'related ground'}).",
            gap=("; ".join(gap_bits).capitalize() + ".") if gap_bits else "None obvious — verify in interview.",
            interview_probe=self._probe(problem, best),
        )

    @staticmethod
    def _labels(ids: set[str]) -> str:
        return ", ".join(caps.LABELS.get(i, i).lower() for i in sorted(ids))

    @staticmethod
    def _probe(problem: Problem, ev: EvidenceUnit | None) -> str:
        if ev is None:
            return (f"Our problem is: {problem.title.lower()}. If you started Monday, "
                    f"what would you do in your first 30 days?")
        return (f"You wrote “{ev.source_text[:90]}…”. What was broken before, what exactly did "
                f"YOU change, and how would that approach work on: {problem.title.lower()}?")

    def structure_brief(self, company: str, role: str, raw: str) -> CompanyBrief:
        chunks = [c.strip(" -•*\t") for c in re.split(r"\n\s*\n|\n(?=\s*[-•*\d])", raw) if c.strip()]
        problems = []
        for i, c in enumerate(chunks, 1):
            first = re.split(r"(?<=[.!?])\s", c, maxsplit=1)[0]
            urgent = re.search(r"\b(urgent|critical|losing|every day|daily|biggest)\b", c, re.I)
            problems.append(Problem(id=f"P{i}", title=first[:80], description=c,
                                    capabilities=caps.detect(c)[:4],
                                    priority=Priority.high if urgent else Priority.medium))
        return CompanyBrief(company=company, role_title=role, problems=problems)


# =========================================================================== LLM base
def _parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


class LLMProvider(Provider):
    """Shared logic; subclasses only implement `_complete(system, user) -> str`."""

    def _complete(self, system: str, user: str) -> str:  # pragma: no cover - network
        raise NotImplementedError

    def _json(self, system: str, user: str, retries: int = 2) -> dict:
        last = None
        for _ in range(retries + 1):
            try:
                return _parse_json(self._complete(system, user))
            except (json.JSONDecodeError, ValueError) as e:
                last = e
                user += "\n\nYour last reply was not valid JSON. Reply with ONLY the JSON object."
        raise RuntimeError(f"Model did not return valid JSON: {last}")

    def extract_evidence(self, redacted_text: str) -> list[EvidenceUnit]:
        data = self._json(EXTRACT_SYSTEM, f"RESUME (already anonymized):\n\n{redacted_text}")
        units = []
        for i, u in enumerate(data.get("evidence", []), 1):
            u["id"] = f"E{i}"
            u["capabilities"] = [c for c in u.get("capabilities", []) if c in caps.CAPABILITIES]
            if u.get("ownership") not in Ownership.__members__:
                u["ownership"] = "unclear"
            units.append(EvidenceUnit(**u))
        return units

    def judge(self, problem: Problem, evidence: list[EvidenceUnit]) -> ProblemMatch:
        ledger = [e.model_dump(include={"id", "source_text", "outcome", "has_metric", "ownership", "section"})
                  for e in evidence]
        user = (f"PROBLEM {problem.id} ({problem.priority.value} priority): {problem.title}\n"
                f"Description: {problem.description}\nSuccess looks like: {problem.success_looks_like}\n"
                f"Capabilities needed: {', '.join(caps.LABELS.get(c, c) for c in problem.capabilities)}\n\n"
                f"EVIDENCE LEDGER:\n{json.dumps(ledger, indent=1)}")
        d = self._json(JUDGE_SYSTEM, user)
        valid = {e.id for e in evidence}
        ids = [i for i in d.get("evidence_ids", []) if i in valid]
        level = max(0, min(4, int(d.get("level", 0))))
        # enforce the "skills list is not evidence" rule in code, not just in the prompt
        if ids and all(next(e for e in evidence if e.id == i).section in ("skills", "summary") for i in ids):
            level = min(level, 1)
        if not ids:
            level = 0 if level <= 1 else 1
        return ProblemMatch(problem_id=problem.id, level=level, score=0, evidence_ids=ids,
                            reasoning=d.get("reasoning", ""), gap=d.get("gap", ""),
                            interview_probe=d.get("interview_probe", ""))

    def structure_brief(self, company: str, role: str, raw: str) -> CompanyBrief:
        d = self._json(BRIEF_SYSTEM, f"Company: {company}\nRole: {role}\n\nWhat's going wrong:\n{raw}")
        probs = []
        for i, p in enumerate(d.get("problems", []), 1):
            p["id"] = f"P{i}"
            p["capabilities"] = [c for c in p.get("capabilities", []) if c in caps.CAPABILITIES]
            probs.append(Problem(**p))
        return CompanyBrief(company=company, role_title=role, problems=probs)


class AnthropicProvider(LLMProvider):
    name = "claude"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.key = api_key or os.environ["ANTHROPIC_API_KEY"]
        self.model = model or os.getenv("PROBLEMFIT_MODEL", "claude-sonnet-5-5")
        self.name = f"claude:{self.model}"

    def _complete(self, system: str, user: str) -> str:  # pragma: no cover - network
        import httpx  # imported lazily so the engine also runs in the browser (Pyodide)
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": self.model, "max_tokens": 4000, "system": system,
                  "messages": [{"role": "user", "content": user}]},
            timeout=120,
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: str | None = None, base_url: str | None = None):
        self.model = model or os.getenv("OLLAMA_MODEL", "llama3.1:8b")
        self.base = (base_url or os.getenv("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.name = f"ollama:{self.model}"

    def _complete(self, system: str, user: str) -> str:  # pragma: no cover - network
        import httpx
        r = httpx.post(
            f"{self.base}/v1/chat/completions",
            json={"model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=300,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def get_provider(name: str | None = None) -> Provider:
    name = (name or os.getenv("PROBLEMFIT_PROVIDER", "auto")).lower()
    if name == "auto":
        name = "claude" if os.getenv("ANTHROPIC_API_KEY") else "offline"
    if name == "claude":
        return AnthropicProvider()
    if name == "ollama":
        return OllamaProvider()
    return OfflineProvider()
