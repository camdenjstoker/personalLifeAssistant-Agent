"""School mail → a daily School report, so the emails themselves can be deleted.

Owner's rule (2026-12-02): school mail (BYU-I, Canvas/Instructure, anything addressed to a
byui.edu address) is read for highlights and then deleted. The report keeps what matters:

    grade       → use grade_tools.record_grade_update instead (its own report)
    money       tuition, fees, refunds, financial aid, payments
    event       classes changes, devotionals, deadlines with a date, meetings
    received    something delivered or received (package, document, transcript)
    person      a real person wrote (professor, TA, classmate, advisor)
    invitation  invited to join a class group, project team, Teams/Slack, study group
    other       anything else worth knowing

Each email is recorded FIRST; only then may it be trashed. config/policy.yaml lets that
single-message Trash call skip the prompt only for message_ids recorded here or in the
grade report in the last few days (see digest_ledger_has).

    data/reports/school/<date>.jsonl   the ledger
    data/reports/school/<date>.md      the readable report
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from langchain_core.tools import tool

from ..settings import paths
from .common import now_local
from .grade_tools import grade_ledger_has

KINDS = ("money", "event", "received", "person", "invitation", "other")
TITLES = {"person": "From people", "invitation": "Invitations to join something", "event": "Events and dates",
          "money": "Money", "received": "Received / delivered", "other": "Other highlights"}


def _dir() -> Path:
    return paths().reports / "school"


def _entries(day: date) -> list[dict]:
    f = _dir() / f"{day.isoformat()}.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def school_ledger_has(message_id: str, days: int = 3) -> bool:
    if not message_id:
        return False
    today = now_local().date()
    return any(e.get("message_id") == message_id
               for d in range(days) for e in _entries(today - timedelta(days=d)))


def digest_ledger_has(message_id: str, days: int = 3) -> bool:
    """Recorded in the grade report OR the School report recently (used by the policy)."""
    return grade_ledger_has(message_id, days) or school_ledger_has(message_id, days)


def _render(day: date) -> str:
    rows = _entries(day)
    lines = [f"# School highlights — {day.isoformat()}", ""]
    if not rows:
        return "\n".join([*lines, "No school highlights today. Grades are in the grade report."]) + "\n"
    for kind in ("person", "invitation", "event", "money", "received", "other"):
        group = [e for e in rows if e["kind"] == kind]
        if not group:
            continue
        lines += [f"## {TITLES[kind]}", ""]
        for e in group:
            action = f" — **to do:** {e['action']}" if e.get("action") else ""
            when = f" ({e['date']})" if e.get("date") else ""
            lines.append(f"- **{e['source']}**{when}: {e['summary']}{action}")
        lines.append("")
    lines.append(f"{len(rows)} school email(s) recorded and moved to Trash "
                 "(recoverable from Gmail's Trash for 30 days).")
    return "\n".join(lines) + "\n"


@tool
def record_school_highlight(message_id: str, kind: str, source: str, summary: str,
                            date_text: str = "", action: str = "") -> str:
    """Record a school email in today's School report BEFORE deleting it.
    kind: money | event | received | person | invitation | other (grades go to
    record_grade_update). source: course, office, or sender ("CSE 310", "Financial Aid",
    "Prof. Smith"). summary: one line, no quoting. action: what the owner must do, if
    anything. Returns 'recorded'; only then trash the email."""
    if not message_id.strip():
        return "Not recorded: message_id is required."
    kind = kind.strip().lower()
    if kind not in KINDS:
        return f"Not recorded: kind must be one of {', '.join(KINDS)} (grades → record_grade_update)."
    day = now_local().date()
    if school_ledger_has(message_id, days=1):
        return "recorded (already in today's report)"
    folder = _dir()
    folder.mkdir(parents=True, exist_ok=True)
    entry = {"message_id": message_id.strip(), "kind": kind, "source": source.strip(),
             "summary": summary.strip(), "date": date_text.strip(), "action": action.strip(),
             "recorded_at": now_local().isoformat(timespec="minutes")}
    with (folder / f"{day.isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    (folder / f"{day.isoformat()}.md").write_text(_render(day), encoding="utf-8")
    return "recorded"


@tool
def read_school_report(date_iso: str = "", days: int = 1) -> str:
    """The School highlights report for a day (default today) or the last N days (max 14)."""
    end = date.fromisoformat(date_iso) if date_iso else now_local().date()
    return "\n".join(_render(end - timedelta(days=d)) for d in range(max(1, min(days, 14)) - 1, -1, -1))


TOOLS = [record_school_highlight, read_school_report]
