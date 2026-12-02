"""Owner rule: grade-update emails are recorded in a grade report, then deleted (trashed)."""
import json

import pytest
from lifeassist import claude_code as cc
from lifeassist.policy import Decision, Policy
from lifeassist.settings import paths
from lifeassist.tools import grade_tools
from lifeassist.tools.common import now_local

TRASH = {"message_id": "g1", "add_label_ids": ["TRASH"]}


@pytest.fixture
def policy():
    return Policy.load(paths().config / "policy.yaml")


def _record(mid="g1", **kw):
    args = {"message_id": mid, "account": "school", "course": "CSE 310", "assignment": "Lab 7",
            "grade": "18/20", **kw}
    return grade_tools.record_grade_update.invoke(args)


def test_trash_asks_until_the_email_is_in_the_grade_report(policy):
    tool = "gmail_modify_gmail_message_labels"
    assert policy.decide_call("email_manager", tool, TRASH)[0] is Decision.APPROVE
    assert _record() == "recorded"
    assert policy.decide_call("email_manager", tool, TRASH)[0] is Decision.ALLOW
    assert policy.decide_call("email_manager", tool, {**TRASH, "remove_label_ids": ["INBOX"]})[0] is Decision.ALLOW
    # A different, unrecorded message still needs the owner.
    assert policy.decide_call("email_manager", tool, {**TRASH, "message_id": "other"})[0] is Decision.APPROVE
    # Trash + another label change, or another agent, is never auto-allowed.
    assert policy.decide_call("email_manager", tool,
                              {**TRASH, "add_label_ids": ["TRASH", "STARRED"]})[0] is Decision.APPROVE
    assert policy.decide_call("calendar_manager", tool, TRASH)[0] is Decision.DENY


def test_hook_deletes_recorded_grade_emails_without_asking():
    assert cc.pre_tool_use({"tool_name": "mcp__gmail__modify_gmail_message_labels",
                            "agent_type": "email-manager", "tool_input": TRASH}
                           )["hookSpecificOutput"]["permissionDecision"] == "ask"
    _record()
    assert cc.pre_tool_use({"tool_name": "mcp__gmail__modify_gmail_message_labels",
                            "agent_type": "email-manager", "tool_input": TRASH}
                           )["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_report_is_readable_and_deduplicated():
    _record()
    _record()                                    # same email twice → one row
    _record("g2", course="Applied Calculus", assignment="Project 3 Task 1", grade="A-", note="regrade")
    day = now_local().date().isoformat()
    md = (paths().reports / "grades" / f"{day}.md").read_text(encoding="utf-8")
    assert "| CSE 310 | Lab 7 | 18/20 |" in md and "| Applied Calculus | Project 3 Task 1 | A- |" in md
    assert "2 grade email(s) recorded" in md
    assert "Lab 7" in grade_tools.read_grade_report.invoke({})
    week = grade_tools.read_grade_report.invoke({"days": 7})
    assert week.count("# Grade updates") == 7


def test_empty_message_id_is_never_recorded():
    assert "required" in grade_tools.record_grade_update.invoke(
        {"message_id": " ", "account": "personal", "course": "x", "assignment": "y", "grade": "z"})
    assert not grade_tools.grade_ledger_has("")


def test_ledger_entries_carry_no_email_bodies():
    _record()
    day = now_local().date().isoformat()
    entry = json.loads((paths().reports / "grades" / f"{day}.jsonl").read_text(encoding="utf-8"))
    assert set(entry) == {"message_id", "account", "course", "assignment", "grade", "posted", "note",
                          "recorded_at"}
