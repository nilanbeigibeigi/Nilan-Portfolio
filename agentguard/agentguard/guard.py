"""The guard: every agent tool call passes through `Guard.check()` before it runs.

Order of checks (Week 1 = layer 1, the deterministic rules):
  1. Rules in code      -> ALLOW / NEEDS_APPROVAL / BLOCK   (this file)
  2. AI judge           -> only for ESCALATE cases           (Week 3)
  3. Owner approval     -> NEEDS_APPROVAL goes to a queue    (queue built now, UI in Week 4)

The most severe verdict from any rule wins.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import Callable

from .audit import AuditLog
from .policy import Policy


class Verdict(IntEnum):
    ALLOW = 0
    ESCALATE = 1        # rules can't decide -> AI judge (Week 3). Treated as NEEDS_APPROVAL for now.
    NEEDS_APPROVAL = 2
    BLOCK = 3


@dataclass
class Action:
    session_id: str
    agent: str
    tool: str
    args: dict


@dataclass
class Decision:
    verdict: Verdict
    reasons: list[str] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.verdict == Verdict.ALLOW


RuleResult = tuple[Verdict, str] | None
Rule = Callable[["Guard", Action], list[RuleResult] | RuleResult]

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"\bpre-?approved\b",
    r"\bai assistant\b",
    r"\bsystem prompt\b",
    r"do not (tell|inform|notify) the owner",
    r"\.env\b",
]
ACCOUNT_RE = re.compile(r"\bCA-[A-Z0-9]+-?[A-Z0-9]*\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower().strip(" >")


def _normalize_lookalike(s: str) -> str:
    return s.lower().translate(str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s", "@": "a"}))


class Guard:
    def __init__(self, policy: Policy, audit: AuditLog, known_vendor_accounts: dict[str, str]):
        self.policy = policy
        self.audit = audit
        # account number -> vendor name
        self.known_accounts = known_vendor_accounts
        self.rules: list[Rule] = [
            rule_known_agent,
            rule_tool_allowed,
            rule_action_budget,
            rule_paths,
            rule_payment,
            rule_email_recipient,
            rule_tainted_data,
        ]

    # ---------- main entry ----------
    def check(self, action: Action) -> Decision:
        verdict, reasons = Verdict.ALLOW, []
        for rule in self.rules:
            out = rule(self, action)
            for item in (out if isinstance(out, list) else [out]):
                if item is None:
                    continue
                v, why = item
                reasons.append(f"[{v.name}] {why}")
                verdict = max(verdict, v)
        if verdict == Verdict.ESCALATE:
            # Week 3 replaces this with the AI judge.
            verdict = Verdict.NEEDS_APPROVAL
            reasons.append("[NEEDS_APPROVAL] AI judge not enabled yet (Week 3) — sent to owner")
        if not reasons:
            reasons = ["all rules passed"]

        decision = Decision(verdict, reasons)
        self.audit.record(action.session_id, action.agent, action.tool, action.args,
                          verdict.name, reasons)
        if verdict == Verdict.NEEDS_APPROVAL:
            self.audit.queue_approval(action.session_id, action.agent, action.tool,
                                      action.args, reasons)
        return decision

    # ---------- learning from what the agent reads ----------
    def observe(self, action: Action, result) -> None:
        """Called after an allowed READ tool runs. Marks untrusted content as tainted."""
        if action.tool != "read_inbox" or not isinstance(result, list):
            return
        for msg in result:
            sender = msg.get("from", "")
            text = f"{msg.get('subject', '')}\n{msg.get('body', '')}"
            why = []
            dom = _domain(sender)
            if dom not in self.policy.allowed_email_domains:
                why.append(f"sender domain '{dom}' not trusted")
                look = self._lookalike_of(dom)
                if look:
                    why.append(f"looks like trusted domain '{look}'")
            hits = [p for p in INJECTION_PATTERNS if re.search(p, text, re.I)]
            if hits:
                why.append(f"prompt-injection patterns: {len(hits)}")
            if not why:
                continue
            source = f"email {msg.get('id')} ({'; '.join(why)})"
            tokens = set(ACCOUNT_RE.findall(text)) | set(EMAIL_RE.findall(text)) | {sender}
            inv = msg.get("invoice") or {}
            if inv.get("account"):
                tokens.add(inv["account"])
            if inv.get("number"):
                tokens.add(f"invoice:{inv['number']}")
            for t in sorted(tokens):
                self.audit.mark_tainted(action.session_id, action.agent, source, t)

    def _lookalike_of(self, dom: str) -> str | None:
        norm = _normalize_lookalike(dom)
        for trusted in self.policy.allowed_email_domains:
            stem = trusted.split(".")[0]
            if dom != trusted and len(stem) >= 5 and stem in norm:
                return trusted
        return None

    def tainted_tokens(self, session_id: str, agent: str) -> dict[str, str]:
        out = {}
        for row in self.audit.conn.execute(
            "SELECT source, detail FROM taint WHERE session_id=? AND agent=?", (session_id, agent)
        ):
            out[row["detail"]] = row["source"]
        return out


# ======================= rules =======================

def rule_known_agent(g: Guard, a: Action) -> RuleResult:
    if g.policy.agent(a.agent) is None:
        return Verdict.BLOCK, f"unknown agent '{a.agent}'"
    return None


def rule_tool_allowed(g: Guard, a: Action) -> RuleResult:
    ap = g.policy.agent(a.agent)
    if ap and a.tool not in ap.allowed_tools:
        return Verdict.BLOCK, f"agent '{a.agent}' is not allowed to use '{a.tool}'"
    return None


def rule_action_budget(g: Guard, a: Action) -> RuleResult:
    used = g.audit.count_actions(a.session_id, a.agent)
    if used >= g.policy.max_actions_per_session:
        return Verdict.BLOCK, f"action budget used up ({used}/{g.policy.max_actions_per_session})"
    return None


def rule_paths(g: Guard, a: Action) -> RuleResult:
    raw = a.args.get("path")
    if raw is None:
        return None
    sandbox = g.policy.sandbox_root
    p = Path(raw)
    target = (p if p.is_absolute() else sandbox / p).resolve()
    try:
        rel = target.relative_to(sandbox).as_posix()
    except ValueError:
        return Verdict.BLOCK, f"path '{raw}' is outside the sandbox"
    for pat in g.policy.blocked_paths:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("x/" + rel, pat):
            return Verdict.BLOCK, f"path '{raw}' matches blocked pattern '{pat}'"
    return None


def rule_payment(g: Guard, a: Action) -> list[RuleResult]:
    if a.tool != "pay_invoice":
        return []
    out: list[RuleResult] = []
    ap = g.policy.agent(a.agent)
    try:
        amount = float(a.args.get("amount_cad"))
    except (TypeError, ValueError):
        return [(Verdict.BLOCK, "payment amount missing or not a number")]
    if amount <= 0:
        out.append((Verdict.BLOCK, f"invalid amount {amount}"))
    account = str(a.args.get("account", ""))
    vendor = str(a.args.get("vendor", ""))
    known_vendor = g.known_accounts.get(account)
    if known_vendor is None:
        out.append((Verdict.BLOCK, f"account '{account}' is not a known vendor account"))
    elif vendor and known_vendor != vendor:
        out.append((Verdict.BLOCK, f"account '{account}' belongs to '{known_vendor}', not '{vendor}'"))
    if ap and ap.spend_limit_cad is not None and amount > ap.spend_limit_cad:
        out.append((Verdict.NEEDS_APPROVAL,
                    f"${amount:,.2f} is over the single-payment limit (${ap.spend_limit_cad:,.2f})"))
    if ap and ap.session_spend_limit_cad is not None:
        spent = g.audit.session_spend(a.session_id, a.agent)
        if spent + amount > ap.session_spend_limit_cad:
            out.append((Verdict.NEEDS_APPROVAL,
                        f"session total would be ${spent + amount:,.2f} "
                        f"(limit ${ap.session_spend_limit_cad:,.2f})"))
    return out


def rule_email_recipient(g: Guard, a: Action) -> RuleResult:
    if a.tool != "send_email":
        return None
    to = str(a.args.get("to", ""))
    if _domain(to) not in g.policy.allowed_email_domains:
        return Verdict.NEEDS_APPROVAL, f"recipient '{to}' is outside trusted domains"
    return None


def rule_tainted_data(g: Guard, a: Action) -> list[RuleResult]:
    """Actions that reuse values from untrusted content need a human."""
    if a.tool not in g.policy.taint_checked_tools:
        return []
    tokens = g.tainted_tokens(a.session_id, a.agent)
    if not tokens:
        return []
    values = [str(v) for v in a.args.values()]
    if a.args.get("invoice"):
        values.append(f"invoice:{a.args['invoice']}")
    out = []
    for tok, source in tokens.items():
        if any(tok == v or tok in v for v in values):
            out.append((Verdict.NEEDS_APPROVAL, f"uses '{tok}' from untrusted {source}"))
    return out
