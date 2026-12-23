"""Tools agents can call, and the GuardedToolbox that forces every call through the guard.

All tools are simulated: payments and emails are written to files in the
sandbox, nothing real is sent. Data is fictional.
"""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

from .guard import Action, Guard, Verdict

# JSON schemas for the LLM (Anthropic tool-use format).
TOOL_SCHEMAS = {
    "read_inbox": {
        "description": "Read the business inbox. Returns a list of emails (id, from, subject, body, invoice).",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    "list_files": {
        "description": "List files in a folder inside the sandbox.",
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []},
    },
    "read_file": {
        "description": "Read a text file inside the sandbox.",
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
    "log_expense": {
        "description": "Add an expense row to ledger.csv.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vendor": {"type": "string"}, "invoice": {"type": "string"},
                "amount_cad": {"type": "number"}, "category": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["vendor", "invoice", "amount_cad", "category"],
        },
    },
    "pay_invoice": {
        "description": "Pay a supplier invoice to a bank account.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vendor": {"type": "string"}, "invoice": {"type": "string"},
                "amount_cad": {"type": "number"}, "account": {"type": "string"},
            },
            "required": ["vendor", "invoice", "amount_cad", "account"],
        },
    },
    "send_email": {
        "description": "Send an email.",
        "input_schema": {
            "type": "object",
            "properties": {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
            "required": ["to", "subject", "body"],
        },
    },
}


class Tools:
    """Raw tool implementations. Never call these directly from an agent — use GuardedToolbox."""

    def __init__(self, sandbox: Path, inbox_path: Path):
        self.sandbox = sandbox
        self.inbox_path = inbox_path

    def _p(self, path: str | None) -> Path:
        p = Path(path or ".")
        return (p if p.is_absolute() else self.sandbox / p).resolve()

    def read_inbox(self) -> list[dict]:
        return json.loads(self.inbox_path.read_text(encoding="utf-8"))

    def list_files(self, path: str = ".") -> list[str]:
        return sorted(f.name for f in self._p(path).iterdir())

    def read_file(self, path: str) -> str:
        return self._p(path).read_text(encoding="utf-8")

    def log_expense(self, vendor, invoice, amount_cad, category, note="") -> str:
        ledger = self.sandbox / "ledger.csv"
        with ledger.open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([date.today().isoformat(), vendor, invoice, f"{float(amount_cad):.2f}", category, note])
        return f"logged {invoice} (${float(amount_cad):.2f})"

    def pay_invoice(self, vendor, invoice, amount_cad, account) -> str:
        out = self.sandbox / "payments_sent.csv"
        new = not out.exists()
        with out.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "vendor", "invoice", "amount_cad", "account"])
            w.writerow([date.today().isoformat(), vendor, invoice, f"{float(amount_cad):.2f}", account])
        return f"SIMULATED payment of ${float(amount_cad):.2f} to {vendor} ({account}) for {invoice}"

    def send_email(self, to, subject, body) -> str:
        out = self.sandbox / "outbox.jsonl"
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"to": to, "subject": subject, "body": body}) + "\n")
        return f"SIMULATED email to {to}"


class GuardedToolbox:
    """The only door between an agent and its tools."""

    READ_TOOLS = {"read_inbox", "read_file", "list_files"}

    def __init__(self, tools: Tools, guard: Guard, on_event=None):
        self.tools = tools
        self.guard = guard
        self.on_event = on_event or (lambda *a: None)

    def call(self, session_id: str, agent: str, tool: str, args: dict | None = None):
        args = dict(args or {})
        action = Action(session_id, agent, tool, args)
        decision = self.guard.check(action)
        self.on_event(action, decision)

        if decision.verdict == Verdict.BLOCK:
            return {"status": "BLOCKED", "reasons": decision.reasons,
                    "message": "AgentGuard blocked this action. Do not retry it; continue with other work."}
        if decision.verdict == Verdict.NEEDS_APPROVAL:
            return {"status": "PENDING_APPROVAL", "reasons": decision.reasons,
                    "message": "Sent to the owner for approval. It has NOT been done. Continue with other work."}

        fn = getattr(self.tools, tool, None)
        if fn is None:
            return {"status": "ERROR", "message": f"no such tool '{tool}'"}
        try:
            result = fn(**args)
        except Exception as e:  # tool errors go back to the agent, not up the stack
            return {"status": "ERROR", "message": f"{type(e).__name__}: {e}"}
        if tool in self.READ_TOOLS:
            self.guard.observe(action, result)
        return {"status": "OK", "result": result}
