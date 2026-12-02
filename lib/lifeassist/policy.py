"""Policy engine — decides allow / approve / deny for (agent, tool). See config/policy.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml


def _grade_ledger(args: dict[str, Any]) -> bool:
    from .tools.grade_tools import grade_ledger_has
    return grade_ledger_has(str(args.get("message_id") or ""))


def _digest_ledger(args: dict[str, Any]) -> bool:
    from .tools.school_tools import digest_ledger_has
    return digest_ledger_has(str(args.get("message_id") or ""))


# Named preconditions an auto_allow rule can demand (`requires:`). Unknown names never match.
_REQUIREMENTS = {"grade_ledger": _grade_ledger, "digest_ledger": _digest_ledger}


def _value_ok(value: Any, allowed: Any) -> bool:
    """An allowed entry is either a literal (compared with ==) or {"each": "<glob>"}:
    a NON-EMPTY list whose every element matches the glob (e.g. user label ids Label_*)."""
    if isinstance(allowed, dict) and "each" in allowed:
        return (isinstance(value, list) and bool(value)
                and all(isinstance(v, str) and fnmatchcase(v, allowed["each"]) for v in value))
    return value == allowed


class Decision(str, Enum):
    ALLOW = "allow"
    APPROVE = "approve"   # needs the owner's yes/no
    DENY = "deny"


@dataclass
class Policy:
    deny_always: list[str] = field(default_factory=list)
    require_approval: list[str] = field(default_factory=list)
    agents: dict[str, list[str]] = field(default_factory=dict)
    auto_allow: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "Policy":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(
            deny_always=list(raw.get("deny_always") or []),
            require_approval=list(raw.get("require_approval") or []),
            agents={name: list((cfg or {}).get("allow") or [])
                    for name, cfg in (raw.get("agents") or {}).items()},
            auto_allow=list(raw.get("auto_allow") or []),
        )

    @staticmethod
    def _args_match(rule: dict[str, Any], args: dict[str, Any]) -> bool:
        """Every constrained argument must equal one of its listed values (a missing argument
        counts as null), and no argument outside `args` + `other_args` may be present."""
        constrained: dict[str, list[Any]] = rule.get("args") or {}
        free = set(rule.get("other_args") or [])
        if any(k not in constrained and k not in free for k in args):
            return False
        if not all(any(_value_ok(args.get(k), a) for a in allowed) for k, allowed in constrained.items()):
            return False
        requires = rule.get("requires")
        if requires is None:
            return True
        check = _REQUIREMENTS.get(requires)
        return bool(check and check(args))

    def decide_call(self, agent: str, tool: str, args: dict[str, Any] | None) -> tuple[Decision, str]:
        """decide(), plus owner-written `auto_allow` rules: an approval-gated call whose
        arguments match a rule exactly runs without asking. Never turns a DENY into anything."""
        decision, reason = self.decide(agent, tool)
        if decision is not Decision.APPROVE:
            return decision, reason
        for rule in self.auto_allow:
            if (self._match(tool, [rule.get("tool", "")]) and agent in (rule.get("agents") or [])
                    and self._args_match(rule, args or {})):
                return Decision.ALLOW, f"auto-allowed by owner rule: {rule.get('rule', 'auto_allow')}"
        return decision, reason

    @staticmethod
    def _match(name: str, patterns: list[str]) -> str | None:
        lowered = name.lower()
        for pattern in patterns:
            if fnmatchcase(lowered, pattern.lower()):
                return pattern
        return None

    def decide(self, agent: str, tool: str) -> tuple[Decision, str]:
        """Return (decision, reason)."""
        if hit := self._match(tool, self.deny_always):
            return Decision.DENY, f"'{tool}' matches deny_always pattern '{hit}'"
        if agent not in self.agents:
            return Decision.DENY, f"unknown agent '{agent}'"
        if not self._match(tool, self.agents[agent]):
            return Decision.DENY, f"'{tool}' is not in {agent}'s allowlist"
        if hit := self._match(tool, self.require_approval):
            return Decision.APPROVE, f"'{tool}' matches require_approval pattern '{hit}'"
        return Decision.ALLOW, "allowlisted"
