"""Small shared tools + the orchestrator's logging tools."""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from langchain_core.tools import tool

from ..audit_log import AuditLog
from ..settings import paths, timezone_name


def now_local() -> datetime:
    return datetime.now(ZoneInfo(timezone_name()))


@tool
def today() -> str:
    """Return today's local date, weekday, and time. Call this instead of guessing the date."""
    n = now_local()
    return json.dumps({"date": n.date().isoformat(), "weekday": n.strftime("%A"),
                       "time": n.strftime("%H:%M"), "tz": timezone_name()})


@tool
def log_event(summary: str, delegated_to: str = "", status: str = "info") -> str:
    """Orchestrator's activity log. Record what was asked, who it was delegated to, and
    the outcome. status: info | delegated | completed | blocked | needs_owner."""
    p = paths()
    p.logs.mkdir(parents=True, exist_ok=True)
    stamp = now_local().strftime("%Y-%m-%d %H:%M")
    who = f" → {delegated_to}" if delegated_to else ""
    with p.activity_log.open("a", encoding="utf-8") as fh:
        fh.write(f"- `{stamp}` **{status}**{who}: {summary}\n")
    AuditLog(p.audit_log).record(agent="orchestrator", event="activity",
                                 detail=f"{status}{who}: {summary}")
    return "logged"


@tool
def read_recent_activity(lines: int = 40) -> str:
    """Read the last N lines of the human-readable activity log (what the team did recently)."""
    p = paths().activity_log
    if not p.exists():
        return "No activity logged yet."
    return "\n".join(p.read_text(encoding="utf-8").splitlines()[-max(1, min(lines, 400)):])
