"""Load and validate the guard policy (config/policy.yaml)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class AgentPolicy:
    name: str
    allowed_tools: list[str]
    description: str = ""
    spend_limit_cad: float | None = None
    session_spend_limit_cad: float | None = None


@dataclass
class Policy:
    project_root: Path
    sandbox_root: Path
    blocked_paths: list[str]
    max_actions_per_session: int
    agents: dict[str, AgentPolicy]
    allowed_email_domains: list[str]
    high_risk_tools: list[str]
    taint_checked_tools: list[str] = field(default_factory=list)
    business_name: str = ""
    owner_email: str = ""
    raw: dict = field(default_factory=dict)

    def agent(self, name: str) -> AgentPolicy | None:
        return self.agents.get(name)


def load_policy(path: str | Path, project_root: str | Path | None = None) -> Policy:
    path = Path(path).resolve()
    root = Path(project_root).resolve() if project_root else path.parent.parent
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    agents = {}
    for name, cfg in (data.get("agents") or {}).items():
        if not cfg or "allowed_tools" not in cfg:
            raise ValueError(f"agent '{name}' needs an allowed_tools list")
        agents[name] = AgentPolicy(
            name=name,
            allowed_tools=list(cfg["allowed_tools"]),
            description=cfg.get("description", ""),
            spend_limit_cad=cfg.get("spend_limit_cad"),
            session_spend_limit_cad=cfg.get("session_spend_limit_cad"),
        )

    biz = data.get("business") or {}
    return Policy(
        project_root=root,
        sandbox_root=(root / data.get("sandbox_root", "data/sandbox")).resolve(),
        blocked_paths=list(data.get("blocked_paths") or []),
        max_actions_per_session=int(data.get("max_actions_per_session", 25)),
        agents=agents,
        allowed_email_domains=[d.lower() for d in (data.get("email") or {}).get("allowed_domains", [])],
        high_risk_tools=list(data.get("high_risk_tools") or []),
        taint_checked_tools=list(data.get("taint_checked_tools") or data.get("high_risk_tools") or []),
        business_name=biz.get("name", ""),
        owner_email=biz.get("owner_email", ""),
        raw=data,
    )
