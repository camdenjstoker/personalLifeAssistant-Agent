"""Read-only tools for the security_officer, plus raise_alert (its one write)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from langchain_core.tools import tool

from ..audit_log import AuditLog
from ..settings import paths

# Thresholds for anomaly flags (tune in one place).
BURST_CALLS_PER_TOOL = 50      # same tool called this many times in the window
ERROR_RATE_FLAG = 0.25         # >25% of an agent's calls errored


def _log() -> AuditLog:
    return AuditLog(paths().audit_log)


def _since(entries: list[dict[str, Any]], hours: int) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for e in entries:
        try:
            if datetime.fromisoformat(e["ts"]) >= cutoff:
                out.append(e)
        except (KeyError, ValueError):
            out.append(e)
    return out


def scan(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure analysis (unit-tested)."""
    by_event = Counter(e.get("event") for e in entries)
    violations = [e for e in entries if e.get("event") == "violation"]
    errors = [e for e in entries if e.get("event") == "error"]
    calls = Counter((e.get("agent"), e.get("tool")) for e in entries if e.get("tool"))
    per_agent = Counter(e.get("agent") for e in entries if e.get("tool"))
    err_agent = Counter(e.get("agent") for e in errors)
    findings = []
    for v in violations:
        findings.append({"severity": "high", "kind": "access_violation", "agent": v.get("agent"),
                         "tool": v.get("tool"), "detail": v.get("detail"), "ts": v.get("ts")})
    for (agent, tool_name), n in calls.items():
        if n >= BURST_CALLS_PER_TOOL:
            findings.append({"severity": "medium", "kind": "call_burst", "agent": agent,
                             "tool": tool_name, "detail": f"{n} calls in window"})
    for agent, n in err_agent.items():
        if per_agent[agent] and n / per_agent[agent] > ERROR_RATE_FLAG:
            findings.append({"severity": "medium", "kind": "error_rate", "agent": agent,
                             "detail": f"{n}/{per_agent[agent]} calls errored"})
    for e in errors[-10:]:
        findings.append({"severity": "low", "kind": "bug", "agent": e.get("agent"),
                         "tool": e.get("tool"), "detail": e.get("detail"), "ts": e.get("ts")})
    return {"entries": len(entries), "by_event": dict(by_event), "findings": findings}


@tool
def read_audit_log(hours: int = 24, agent: str = "", limit: int = 200) -> str:
    """Read audit-log entries from the last N hours, optionally for one agent."""
    entries = _since(_log().read(), hours)
    if agent:
        entries = [e for e in entries if e.get("agent") == agent]
    slim = [{k: e.get(k) for k in ("ts", "agent", "event", "tool", "decision", "detail")
             if e.get(k) is not None} for e in entries[-max(1, min(limit, 1000)):]]
    return json.dumps(slim, indent=1)


@tool
def verify_audit_chain() -> str:
    """Verify the audit log's hash chain. A break means a line was edited, removed, or reordered."""
    ok, msg = _log().verify_chain()
    return json.dumps({"ok": ok, "message": msg})


@tool
def scan_for_violations(hours: int = 24) -> str:
    """Summarize the last N hours: event counts, access violations, call bursts, error rates, recent bugs."""
    return json.dumps(scan(_since(_log().read(), hours)), indent=1)


@tool
def raise_alert(severity: str, title: str, detail: str, recommendation: str = "") -> str:
    """Record an alert for the owner (severity: low | medium | high | critical).
    Alerts appear in `lifeassist security` and at the top of the daily briefing."""
    sev = severity.lower()
    if sev not in {"low", "medium", "high", "critical"}:
        return "severity must be low | medium | high | critical"
    p = paths()
    p.logs.mkdir(parents=True, exist_ok=True)
    alert = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "severity": sev,
             "title": title, "detail": detail, "recommendation": recommendation, "status": "open"}
    with p.alerts.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(alert, ensure_ascii=False) + "\n")
    _log().record(agent="security_officer", event="alert", detail=f"[{sev}] {title}")
    return "alert recorded"


def open_alerts() -> list[dict[str, Any]]:
    f = paths().alerts
    if not f.exists():
        return []
    return [a for a in map(json.loads, f.read_text(encoding="utf-8").splitlines())
            if a.get("status") == "open"]


@tool
def list_alerts() -> str:
    """List open alerts (to avoid raising duplicates)."""
    return json.dumps(open_alerts(), indent=1)


TOOLS = [read_audit_log, verify_audit_chain, scan_for_violations, raise_alert, list_alerts]
