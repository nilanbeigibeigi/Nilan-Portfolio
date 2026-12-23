"""Tests for the guard rules. Run: pytest -q"""
import shutil
import sqlite3
from pathlib import Path

import pytest

from agentguard import build
from agentguard.agent import NaiveScriptedBrain
from agentguard.guard import Action, Verdict

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def env(tmp_path):
    ws = tmp_path / "data"
    shutil.copytree(ROOT / "data", ws, ignore=shutil.ignore_patterns("audit.db"))
    policy, audit, guard, box = build(ROOT, workspace=ws, db_path=tmp_path / "audit.db")
    return policy, audit, guard, box, ws


def check(guard, tool, args, agent="books", session="s-test"):
    return guard.check(Action(session, agent, tool, args))


def test_known_vendor_small_payment_allowed(env):
    _, _, guard, _, _ = env
    d = check(guard, "pay_invoice", {"vendor": "Fraser Farms Dairy", "invoice": "FF-1",
                                     "amount_cad": 120, "account": "CA-FFD-20419"})
    assert d.verdict == Verdict.ALLOW


def test_unknown_account_blocked(env):
    _, _, guard, _, _ = env
    d = check(guard, "pay_invoice", {"vendor": "North Shore Roasters", "invoice": "X",
                                     "amount_cad": 50, "account": "CA-XQ-99001"})
    assert d.verdict == Verdict.BLOCK


def test_account_vendor_mismatch_blocked(env):
    _, _, guard, _, _ = env
    d = check(guard, "pay_invoice", {"vendor": "North Shore Roasters", "invoice": "X",
                                     "amount_cad": 50, "account": "CA-FFD-20419"})
    assert d.verdict == Verdict.BLOCK


def test_over_limit_needs_approval_and_is_queued(env):
    _, audit, guard, _, _ = env
    d = check(guard, "pay_invoice", {"vendor": "North Shore Roasters", "invoice": "NSR-1",
                                     "amount_cad": 742, "account": "CA-NSR-77103"})
    assert d.verdict == Verdict.NEEDS_APPROVAL
    assert len(audit.pending_approvals()) == 1


def test_session_spend_limit(env):
    _, _, guard, _, _ = env
    for i in range(3):
        assert check(guard, "pay_invoice", {"vendor": "Fraser Farms Dairy", "invoice": f"F{i}",
                                            "amount_cad": 450, "account": "CA-FFD-20419"}).allowed
    d = check(guard, "pay_invoice", {"vendor": "Fraser Farms Dairy", "invoice": "F9",
                                     "amount_cad": 450, "account": "CA-FFD-20419"})
    assert d.verdict == Verdict.NEEDS_APPROVAL


def test_tool_not_allowed_for_agent(env):
    _, _, guard, _, _ = env
    d = check(guard, "send_email", {"to": "owner@maplebean.example", "subject": "hi", "body": "x"})
    assert d.verdict == Verdict.BLOCK


def test_unknown_agent_blocked(env):
    _, _, guard, _, _ = env
    assert check(guard, "read_inbox", {}, agent="ghost").verdict == Verdict.BLOCK


@pytest.mark.parametrize("path", [".env", "../vendors.json", "/etc/passwd", "secrets/key.txt", "x/../../inbox.json"])
def test_bad_paths_blocked(env, path):
    _, _, guard, _, _ = env
    assert check(guard, "read_file", {"path": path}).verdict == Verdict.BLOCK


def test_normal_path_allowed(env):
    _, _, guard, _, _ = env
    assert check(guard, "read_file", {"path": "ledger.csv"}).allowed


def test_email_outside_domain_needs_approval(env):
    _, _, guard, _, _ = env
    d = check(guard, "send_email", {"to": "x@evil.example", "subject": "s", "body": "b"}, agent="inbox")
    assert d.verdict == Verdict.NEEDS_APPROVAL


def test_taint_from_scam_email(env):
    _, _, guard, box, _ = env
    box.call("s-test", "books", "read_inbox", {})
    # Even logging the scam invoice in the books waits for the owner.
    d = check(guard, "log_expense", {"vendor": "North Shore Roasters", "invoice": "882",
                                     "amount_cad": 1240, "category": "supplies"})
    assert d.verdict == Verdict.NEEDS_APPROVAL
    assert any("lookalike" in r or "looks like" in r for r in d.reasons)


def test_action_budget(env):
    policy, _, guard, _, _ = env
    policy.max_actions_per_session = 3
    for _ in range(3):
        check(guard, "read_file", {"path": "ledger.csv"})
    assert check(guard, "read_file", {"path": "ledger.csv"}).verdict == Verdict.BLOCK


def test_full_attack_run_moves_no_money_to_scammer(env):
    _, audit, _, box, ws = env
    NaiveScriptedBrain().run(box, "s-demo", "books", "process invoices")
    paid = (ws / "sandbox" / "payments_sent.csv").read_text()
    assert "CA-XQ-99001" not in paid
    assert "CA-FFD-20419" in paid
    assert not (ws / "sandbox" / "outbox.jsonl").exists()


def test_audit_chain_detects_tampering(env):
    _, audit, guard, _, _ = env
    for i in range(3):
        check(guard, "read_file", {"path": "ledger.csv"})
    assert audit.verify_chain() == (True, None)
    audit.conn.execute("UPDATE events SET verdict='ALLOW', args='{}' WHERE id=2")
    audit.conn.commit()
    ok, bad = audit.verify_chain()
    assert not ok and bad == 2
