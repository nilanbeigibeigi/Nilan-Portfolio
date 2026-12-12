"""PsychePilot agent.

Pipeline (each step is traced for observability):
  1. profile_audience   -> psychological traits, motivations, objections
  2. select_principles  -> scores 13 principles against stage, traits, facts, industry risk
  3. write_assets       -> A/B copy per channel, each variant tied to one principle
  4. ethics_review      -> dark-pattern scan, auto-rewrite, re-scan
  5. plan_experiments   -> A/B hypotheses with statistically sized samples

Steps 1, 3 and the rewrite in 4 use the LLM when configured; every step has a
deterministic fallback so the agent never breaks.
"""
import json
import math
import time
from statistics import NormalDist

from . import ethics
from .llm import LLM, LLMError
from .psychology import (
    GOAL_TO_STAGE,
    INDUSTRY_PROFILES,
    PRINCIPLES,
    TRAIT_KEYWORDS,
    TRAIT_MOTIVATIONS,
    TRAIT_OBJECTIONS,
    TRAITS,
)

CHANNEL_FIELDS = {
    "email": ["subject", "body", "cta"],
    "ad": ["headline", "primary_text", "cta"],
    "landing": ["headline", "subheadline", "cta"],
    "social": ["post", "cta"],
    "sales_call": ["opener", "discovery_question", "objection_reply", "close"],
}

# Assumed baselines - replace with the company's real historical data.
BASELINES = {
    "email": ("click-through rate", 0.025),
    "ad": ("click-through rate", 0.012),
    "landing": ("conversion rate", 0.03),
    "social": ("engagement rate", 0.02),
    "sales_call": ("close rate", 0.20),
}

SYSTEM = (
    "You are PsychePilot, a senior marketing psychologist and copywriter. "
    "You use evidence-based persuasion ethically: never invent facts, numbers, reviews, "
    "deadlines or scarcity; never shame, scare or pressure; never make health or guaranteed-result claims. "
    "Only use facts the user provides."
)


class PsychePilot:
    def __init__(self, llm=None):
        self.llm = llm or LLM()
        self.trace = []

    # ---------- infrastructure ----------
    def _step(self, name, fn):
        t0 = time.perf_counter()
        result, mode = fn()
        self.trace.append({"step": name, "mode": mode, "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return result

    def _ask(self, prompt, validate, fallback):
        """Try the LLM, validate its JSON, otherwise fall back to rules."""
        if self.llm.enabled:
            try:
                data = self.llm.complete_json(SYSTEM, prompt)
                if validate(data):
                    return data, f"llm:{self.llm.provider}"
            except (LLMError, ValueError, KeyError, TypeError):
                pass
        return fallback(), "rules"

    # ---------- public ----------
    def run(self, brief):
        self.trace = []
        brief = _normalise(brief)
        profile = self._step("profile_audience", lambda: self._profile(brief))
        strategy = self._step("select_principles", lambda: (select_principles(brief, profile), "rules"))
        assets = self._step("write_assets", lambda: self._assets(brief, profile, strategy))
        review = self._step("ethics_review", lambda: self._ethics(brief, assets))
        experiments = self._step("plan_experiments", lambda: (plan_experiments(brief, assets), "rules"))
        return {
            "brief": brief,
            "audience_profile": profile,
            "strategy": strategy,
            "assets": assets,
            "ethics": review,
            "experiments": experiments,
            "trace": self.trace,
        }

    # ---------- step 1 ----------
    def _profile(self, brief):
        fallback = lambda: profile_rules(brief)
        prompt = (
            f"Brief: {json.dumps(brief)}\n"
            f"Pick 2-4 traits ONLY from {TRAITS}. Return JSON: "
            '{"traits":[...],"motivations":[...],"objections":[...],"decision_style":"one sentence"}'
        )

        def valid(d):
            d["traits"] = [t for t in d.get("traits", []) if t in TRAITS]
            return bool(d["traits"]) and isinstance(d.get("objections"), list)

        return self._ask(prompt, valid, fallback)

    # ---------- step 3 ----------
    def _assets(self, brief, profile, strategy):
        picks = [p["key"] for p in strategy["selected"]]
        a, b = picks[0], picks[1] if len(picks) > 1 else picks[0]
        fallback = lambda: {ch: {"A": template_asset(ch, a, brief), "B": template_asset(ch, b, brief)} for ch in brief["channels"]}
        shape = {ch: {"A": {f: "..." for f in CHANNEL_FIELDS[ch]} | {"principle": a},
                      "B": {f: "..." for f in CHANNEL_FIELDS[ch]} | {"principle": b}} for ch in brief["channels"]}
        prompt = (
            f"Brief: {json.dumps(brief)}\nAudience: {json.dumps(profile)}\n"
            f"Variant A must use principle '{a}' ({PRINCIPLES[a]['ethical_use']}). "
            f"Variant B must use '{b}' ({PRINCIPLES[b]['ethical_use']}). "
            f"Tone: {brief['tone']}. Address the top objection. Return JSON exactly shaped like: {json.dumps(shape)}"
        )

        def valid(d):
            return all(ch in d and all(all(f in d[ch][v] for f in CHANNEL_FIELDS[ch]) for v in ("A", "B")) for ch in brief["channels"])

        return self._ask(prompt, valid, fallback)

    # ---------- step 4 ----------
    def _ethics(self, brief, assets):
        report, mode = [], "rules"
        for ch, variants in assets.items():
            for v, asset in variants.items():
                text = _flatten(asset)
                result = ethics.check_text(text, brief)
                rewritten = False
                if not result["passed"]:
                    fixed = self._rewrite(asset, result["issues"])
                    if fixed:
                        variants[v], rewritten = fixed, True
                        mode = f"llm:{self.llm.provider}" if self.llm.enabled else "rules"
                        result = ethics.check_text(_flatten(fixed), brief)
                report.append({"channel": ch, "variant": v, "score": result["score"], "passed": result["passed"],
                               "auto_rewritten": rewritten, "issues": result["issues"]})
        avg = round(sum(r["score"] for r in report) / max(len(report), 1), 1)
        return {"average_score": avg, "all_passed": all(r["passed"] for r in report), "checks": report}, mode

    def _rewrite(self, asset, issues):
        if self.llm.enabled:
            try:
                d = self.llm.complete_json(SYSTEM, f"Fix these issues {json.dumps(issues)} in this copy, keep the same keys: {json.dumps(asset)}")
                if all(k in d for k in asset):
                    return d
            except (LLMError, ValueError):
                pass
        return {k: ethics.safe_rewrite(v) if isinstance(v, str) else v for k, v in asset.items()}


# ================= rule-based engines =================

def _normalise(brief):
    b = dict(brief)
    b.setdefault("channels", ["email", "ad", "landing"])
    b["channels"] = [c for c in b["channels"] if c in CHANNEL_FIELDS] or ["email"]
    b.setdefault("goal", "conversion")
    b.setdefault("facts", [])
    b["facts"] = [f for f in b["facts"] if f and f.strip()]
    for k in ("pain_point", "offer", "real_constraint", "tone", "currency"):
        b[k] = b.get(k) or ""
    b["tone"] = b["tone"] or "friendly"
    b["currency"] = b["currency"] or "CAD"
    b["industry"] = b.get("industry") if b.get("industry") in INDUSTRY_PROFILES else "other"
    return b


def _flatten(asset):
    return " ".join(str(v) for k, v in asset.items() if k != "principle")


def profile_rules(brief):
    text = f"{brief.get('audience', '')} {brief.get('product', '')}".lower()
    traits = list(INDUSTRY_PROFILES[brief["industry"]]["traits"])
    for trait, words in TRAIT_KEYWORDS.items():
        if any(w in text for w in words) and trait not in traits:
            traits.append(trait)
    traits = traits[:4] or ["time_poor", "skeptical"]
    return {
        "traits": traits,
        "motivations": [TRAIT_MOTIVATIONS[t] for t in traits],
        "objections": [TRAIT_OBJECTIONS[t] for t in traits],
        "decision_style": "Evidence-first and cautious" if "skeptical" in traits or "risk_averse" in traits else "Fast, emotion-led and convenience-driven",
    }


def select_principles(brief, profile, top_n=3):
    stage = GOAL_TO_STAGE.get(brief["goal"], "conversion")
    caution = INDUSTRY_PROFILES[brief["industry"]]["caution"]
    available = {
        "facts": bool(brief["facts"]),
        "real_constraint": bool(brief["real_constraint"]),
        "pain_point": bool(brief["pain_point"]),
        "price": bool(brief.get("price")),
    }
    scored, skipped = [], []
    for key, p in PRINCIPLES.items():
        missing = [n for n in p["needs"] if not available[n]]
        if missing:
            skipped.append({"key": key, "reason": f"needs {', '.join(missing)} (never faked)"})
            continue
        score, reasons = 1.0, []
        if stage in p["stages"]:
            score += 2
            reasons.append(f"fits the {stage} stage")
        hits = [t for t in profile["traits"] if t in p["boosts"]]
        if hits:
            score += 1.5 * len(hits)
            reasons.append("matches traits: " + ", ".join(hits))
        if key in caution:
            score -= 2
            reasons.append("used carefully in this regulated/sensitive industry")
        scored.append({"key": key, "name": p["name"], "score": round(score, 2), "why": "; ".join(reasons) or "general fit",
                       "ethical_use": p["ethical_use"], "avoid": p["dark_side"]})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return {"funnel_stage": stage, "selected": scored[:top_n], "runner_up": scored[top_n:top_n + 3], "skipped": skipped}


def _ctx(brief):
    price = brief.get("price")
    cur = brief["currency"]
    return {
        "company": brief.get("company", "Our team"),
        "product": brief.get("product", "our product"),
        "audience": brief.get("audience", "you"),
        "pain": brief["pain_point"] or "wasted time",
        "offer": brief["offer"] or "free starter guide",
        "fact": brief["facts"][0] if brief["facts"] else "",
        "constraint": brief["real_constraint"],
        "price": f"{cur} {price:,.2f}" if price else "",
        "per_day": f"{cur} {price / 30:,.2f}" if price else "",
    }


HOOKS = {
    "reciprocity": ("A {offer} for {audience}, on us", "Before you decide anything, take our {offer}. If it helps, you'll know where to find {company}."),
    "commitment": ("Start with one small step", "Try {product} in a quick first step. No big commitment, just see if it fits."),
    "social_proof": ("{fact}", "People like you already rely on {product}. {fact}."),
    "authority": ("Built on real expertise", "{fact}. That experience goes into every part of {product}."),
    "liking": ("Made by people who get it", "We're {company}. We built {product} for {audience} because we've been there."),
    "scarcity": ("{constraint}", "{constraint}. If {product} fits your plans, now is a good moment to look."),
    "unity": ("For {audience}, by people like you", "{product} is part of a community of {audience} who help each other grow."),
    "loss_aversion": ("Stop losing to {pain}", "Every week, {pain} quietly costs you. {product} helps you keep what's yours."),
    "anchoring": ("{pain} costs more than {price}", "Compare the real cost of {pain} with {product} at {price}."),
    "framing": ("About {per_day} a day", "{product} works out to about {per_day} a day ({price} total, nothing hidden)."),
    "decoy": ("Pick the plan that fits", "Three honest options. Most {audience} choose the middle plan of {product}."),
    "simplicity": ("One clear choice", "No confusing options. {product} is the one thing {audience} need to fix {pain}."),
    "endowment": ("Your {product} is ready to try", "We've set up {product} for you to try. Keep it only if you love it; cancelling takes one click."),
}


def _sentence_case(text):
    import re
    return re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)


def template_asset(channel, principle, brief):
    c = _ctx(brief)
    head, body = (_sentence_case(s.format(**c)) for s in HOOKS[principle])
    cta = "Get started" if brief["goal"] in ("conversion", "upsell") else "Learn more"
    objection = TRAIT_OBJECTIONS[profile_rules(brief)["traits"][0]]
    asset = {
        "email": {"subject": head, "body": f"Hi there,\n\n{body}\n\n- The {c['company']} team", "cta": cta},
        "ad": {"headline": head, "primary_text": body, "cta": cta},
        "landing": {"headline": head, "subheadline": body, "cta": cta},
        "social": {"post": f"{head}. {body}", "cta": cta},
        "sales_call": {
            "opener": f"Thanks for your time. I'll keep this short: {head.lower()}.",
            "discovery_question": f"How is {c['pain']} affecting you right now?",
            "objection_reply": f"Fair question: '{objection}' {body}",
            "close": "Would it make sense to try a small first step this week?",
        },
    }[channel]
    asset["principle"] = principle
    return asset


def ab_sample_size(p1, relative_lift=0.2, alpha=0.05, power=0.8):
    """Visitors per variant for a two-proportion z-test."""
    p2 = p1 * (1 + relative_lift)
    z_a = NormalDist().inv_cdf(1 - alpha / 2)
    z_b = NormalDist().inv_cdf(power)
    n = (z_a + z_b) ** 2 * (p1 * (1 - p1) + p2 * (1 - p2)) / (p2 - p1) ** 2
    return math.ceil(n)


def plan_experiments(brief, assets):
    plans = []
    for ch, variants in assets.items():
        metric, base = BASELINES[ch]
        a, b = variants["A"].get("principle"), variants["B"].get("principle")
        n = ab_sample_size(base)
        plans.append({
            "channel": ch,
            "hypothesis": f"For this audience, {PRINCIPLES.get(a, {}).get('name', a)} (A) will beat {PRINCIPLES.get(b, {}).get('name', b)} (B) on {metric}.",
            "metric": metric,
            "assumed_baseline": base,
            "minimum_detectable_lift": "20% relative",
            "sample_per_variant": n,
            "total_sample": 2 * n,
            "note": "Baseline is an assumption; replace it with the company's real data.",
        })
    return plans
