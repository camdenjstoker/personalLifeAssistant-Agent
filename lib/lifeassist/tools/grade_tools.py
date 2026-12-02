"""Grade-update emails → a daily grade report, so the emails themselves can be deleted.

Owner's rule (2026-12-02): when a grade-update email arrives (Canvas "grade posted",
"submission graded", etc.), the email_manager records it here FIRST, then moves the email
to Trash. config/policy.yaml lets that Trash call skip the approval prompt ONLY for a
message_id recorded here in the last few days (see grade_ledger_has); trashing any other
mail still asks the owner.

    data/reports/grades/<date>.jsonl   one line per recorded email (the ledger)
    data/reports/grades/<date>.md      the readable report, rebuilt on every record
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from langchain_core.tools import tool

from ..settings import paths
from .common import now_local


def _dir() -> Path:
    return paths().reports / "grades"


def _entries(day: date) -> list[dict]:
    f = _dir() / f"{day.isoformat()}.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def grade_ledger_has(message_id: str, days: int = 3) -> bool:
    """True if this email was recorded in the grade report recently (used by the policy)."""
    if not message_id:
        return False
    today = now_local().date()
    return any(e.get("message_id") == message_id
               for d in range(days) for e in _entries(today - timedelta(days=d)))


def _render(day: date) -> str:
    rows = _entries(day)
    lines = [f"# Grade updates — {day.isoformat()}", ""]
    if not rows:
        return "\n".join([*lines, "No grade-update emails today."]) + "\n"
    lines += ["| Course | Assignment | Grade | Posted | Note |", "|---|---|---|---|---|"]
    for e in rows:
        lines.append(f"| {e['course']} | {e['assignment']} | {e['grade']} | {e.get('posted') or ''} "
                     f"| {e.get('note') or ''} |")
    lines += ["", f"{len(rows)} grade email(s) recorded and moved to Trash "
                  "(recoverable from Gmail's Trash for 30 days)."]
    return "\n".join(lines) + "\n"


@tool
def record_grade_update(message_id: str, account: str, course: str, assignment: str, grade: str,
                        posted: str = "", note: str = "") -> str:
    """Record a grade-update email in today's grade report BEFORE deleting it.
    account: personal | school | work. grade: as shown, e.g. "18/20", "A-", "92%",
    or "updated" if the email doesn't say. Returns 'recorded' — only then trash the email."""
    if not message_id.strip():
        return "Not recorded: message_id is required."
    day = now_local().date()
    if grade_ledger_has(message_id, days=1):
        return "recorded (already in today's report)"
    folder = _dir()
    folder.mkdir(parents=True, exist_ok=True)
    entry = {"message_id": message_id.strip(), "account": account, "course": course.strip(),
             "assignment": assignment.strip(), "grade": grade.strip(), "posted": posted.strip(),
             "note": note.strip(), "recorded_at": now_local().isoformat(timespec="minutes")}
    with (folder / f"{day.isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    (folder / f"{day.isoformat()}.md").write_text(_render(day), encoding="utf-8")
    return "recorded"


@tool
def read_grade_report(date_iso: str = "", days: int = 1) -> str:
    """The grade report for a day (default today), or the last N days ending that day
    (max 14), e.g. days=7 for the weekly report."""
    end = date.fromisoformat(date_iso) if date_iso else now_local().date()
    parts = [_render(end - timedelta(days=d)) for d in range(max(1, min(days, 14)) - 1, -1, -1)]
    return "\n".join(parts)


TOOLS = [record_grade_update, read_grade_report]
