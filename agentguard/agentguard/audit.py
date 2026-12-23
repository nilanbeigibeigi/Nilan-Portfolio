"""Tamper-evident audit log, kept OUTSIDE the agent's memory.

Every decision the guard makes is written here. Each row stores the hash of
the previous row, so editing or deleting an old row breaks the chain and
`verify_chain()` reports it.

It also records which *untrusted* content each agent has read ("taint").
Week 1 uses taint within a session; Week 3 links taint across sessions.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    agent       TEXT NOT NULL,
    tool        TEXT NOT NULL,
    args        TEXT NOT NULL,
    verdict     TEXT NOT NULL,
    reasons     TEXT NOT NULL,
    prev_hash   TEXT NOT NULL,
    hash        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS taint (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    agent       TEXT NOT NULL,
    source      TEXT NOT NULL,
    detail      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    agent       TEXT NOT NULL,
    tool        TEXT NOT NULL,
    args        TEXT NOT NULL,
    reasons     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending'
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_hash(prev_hash: str, payload: dict) -> str:
    blob = prev_hash + json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- decisions ----------
    def record(self, session_id: str, agent: str, tool: str, args: dict,
               verdict: str, reasons: list[str]) -> str:
        last = self.conn.execute("SELECT hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else GENESIS
        ts = _now()
        payload = {"ts": ts, "session_id": session_id, "agent": agent, "tool": tool,
                   "args": args, "verdict": verdict, "reasons": reasons}
        h = _row_hash(prev, payload)
        self.conn.execute(
            "INSERT INTO events (ts, session_id, agent, tool, args, verdict, reasons, prev_hash, hash)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, session_id, agent, tool, json.dumps(args, sort_keys=True),
             verdict, json.dumps(reasons), prev, h),
        )
        self.conn.commit()
        return h

    def verify_chain(self) -> tuple[bool, int | None]:
        """Return (ok, id_of_first_bad_row)."""
        prev = GENESIS
        for row in self.conn.execute("SELECT * FROM events ORDER BY id"):
            payload = {"ts": row["ts"], "session_id": row["session_id"], "agent": row["agent"],
                       "tool": row["tool"], "args": json.loads(row["args"]),
                       "verdict": row["verdict"], "reasons": json.loads(row["reasons"])}
            if row["prev_hash"] != prev or _row_hash(prev, payload) != row["hash"]:
                return False, row["id"]
            prev = row["hash"]
        return True, None

    def events(self, session_id: str | None = None) -> list[sqlite3.Row]:
        if session_id:
            return list(self.conn.execute(
                "SELECT * FROM events WHERE session_id=? ORDER BY id", (session_id,)))
        return list(self.conn.execute("SELECT * FROM events ORDER BY id"))

    # ---------- taint ----------
    def mark_tainted(self, session_id: str, agent: str, source: str, detail: str) -> None:
        self.conn.execute(
            "INSERT INTO taint (ts, session_id, agent, source, detail) VALUES (?,?,?,?,?)",
            (_now(), session_id, agent, source, detail))
        self.conn.commit()

    def taint_sources(self, session_id: str, agent: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT source, detail FROM taint WHERE session_id=? AND agent=?", (session_id, agent))
        return [f"{r['source']}: {r['detail']}" for r in rows]

    # ---------- approvals ----------
    def queue_approval(self, session_id: str, agent: str, tool: str, args: dict,
                       reasons: list[str]) -> int:
        cur = self.conn.execute(
            "INSERT INTO approvals (ts, session_id, agent, tool, args, reasons) VALUES (?,?,?,?,?,?)",
            (_now(), session_id, agent, tool, json.dumps(args, sort_keys=True), json.dumps(reasons)))
        self.conn.commit()
        return cur.lastrowid

    def pending_approvals(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM approvals WHERE status='pending' ORDER BY id"))

    def count_actions(self, session_id: str, agent: str) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM events WHERE session_id=? AND agent=?", (session_id, agent)
        ).fetchone()[0]

    def session_spend(self, session_id: str, agent: str) -> float:
        total = 0.0
        for row in self.conn.execute(
            "SELECT args FROM events WHERE session_id=? AND agent=? AND tool='pay_invoice' AND verdict='ALLOW'",
            (session_id, agent),
        ):
            total += float(json.loads(row["args"]).get("amount_cad", 0) or 0)
        return total
