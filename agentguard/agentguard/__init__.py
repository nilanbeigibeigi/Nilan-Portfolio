"""AgentGuard Crew — a safety layer that checks every AI agent action before it runs."""
from .audit import AuditLog
from .guard import Action, Decision, Guard, Verdict
from .policy import Policy, load_policy
from .tools import GuardedToolbox, Tools

__all__ = ["AuditLog", "Action", "Decision", "Guard", "Verdict", "Policy", "load_policy",
           "GuardedToolbox", "Tools", "build"]
__version__ = "0.1.0"


def build(project_root, workspace=None, db_path=None, on_event=None):
    """Wire policy + audit + guard + tools together.

    workspace: folder holding a copy of data/ to run against (keeps the originals clean).
    """
    import json
    from pathlib import Path

    root = Path(project_root).resolve()
    policy = load_policy(root / "config" / "policy.yaml", root)
    data_dir = Path(workspace).resolve() if workspace else root / "data"
    policy.sandbox_root = (data_dir / "sandbox").resolve()
    vendors = json.loads((data_dir / "vendors.json").read_text(encoding="utf-8"))
    known_accounts = {v["account"]: name for name, v in vendors.items()}
    audit = AuditLog(db_path or (data_dir / "audit.db"))
    guard = Guard(policy, audit, known_accounts)
    tools = Tools(policy.sandbox_root, data_dir / "inbox.json")
    return policy, audit, guard, GuardedToolbox(tools, guard, on_event)
