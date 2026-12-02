"""Deterministic tools: categorization, to-do files, scheduling, workbook, security scan."""
import json
from datetime import date

from lifeassist.tools import email_tools, planner_tools, security_tools
from lifeassist.tools.calendar_tools import plan_blocks


# ── email ─────────────────────────────────────────────────
def test_categorize_school_and_bills():
    r = email_tools.classify("notifications@instructure.com", "Assignment due tomorrow", "")
    assert r["category"] == "School" and r["priority"] == 1
    r = email_tools.classify("billing@power.com", "Your statement is ready", "amount due Dec 12")
    assert r["category"] == "Bills" and r["priority"] == 2


def test_categorize_church_and_spam():
    assert email_tools.classify("clerk@ward.org", "Ward Christmas party", "sacrament")["category"] == "Church"
    spam = email_tools.classify("deals@shop.com", "Limited time: 50% off", "act now")
    assert spam["category"] == "Spam" and spam["priority"] == 4


def test_todo_roundtrip(isolated_data):
    out = email_tools.save_daily_todo.invoke({"items": [
        {"title": "Submit stats homework", "category": "School", "priority": 1, "est_minutes": 60},
        {"title": "Pay power bill", "category": "Bills", "priority": 2, "est_minutes": 10},
    ]})
    assert "2 items" in out
    data = json.loads(email_tools.read_daily_todo.invoke({}))
    assert [i["title"] for i in data["items"]] == ["Submit stats homework", "Pay power bill"]
    md = next((isolated_data / "todo").glob("*.md")).read_text(encoding="utf-8")
    assert "## School" in md and "- [ ] (P1, ~60m) Submit stats homework" in md


def test_unsubscribe_plan_never_marks_links_agent_safe():
    plan = json.loads(email_tools.plan_unsubscribe.invoke({
        "sender": "news@shop.com",
        "list_unsubscribe_header": "<mailto:unsub@shop.com?subject=unsubscribe>, <https://shop.com/u/123>",
        "list_unsubscribe_post_header": "List-Unsubscribe=One-Click",
    }))
    methods = {o["method"]: o for o in plan["options"]}
    assert methods["mailto"]["safe_for_agent"] is True
    assert methods["https-one-click"]["safe_for_agent"] is False


# ── calendar ──────────────────────────────────────────────
def test_time_blocks_avoid_busy_and_respect_priority():
    day = date(2026, 12, 1)
    tasks = [{"title": "low", "minutes": 30, "priority": 3},
             {"title": "urgent", "minutes": 60, "priority": 1}]
    busy = [{"start": "2026-12-01T08:00:00", "end": "2026-12-01T12:00:00", "title": "class"}]
    plan = plan_blocks(tasks, busy, day, buffer_minutes=10)
    first = plan["scheduled"][0]
    assert first["title"] == "urgent" and first["start"].startswith("2026-12-01T12:10")
    assert plan["unscheduled"] == []


def test_time_blocks_report_what_does_not_fit():
    plan = plan_blocks([{"title": "huge", "minutes": 300, "priority": 1}],
                       [{"start": "2026-12-01T10:00:00", "end": "2026-12-01T18:00:00"}],
                       date(2026, 12, 1), day_start="08:00", day_end="21:00")
    assert plan["scheduled"] == [] and plan["unscheduled"][0]["title"] == "huge"


# ── workbook ──────────────────────────────────────────────
def test_workbook_template_write_and_upsert(isolated_data):
    assert "Created" in planner_tools.create_template()
    sheets = json.loads(planner_tools.workbook_list_sheets.invoke({}))
    assert {"Bills", "Meals", "Inventory", "ScriptureStudy"} <= set(sheets)

    w = planner_tools.workbook_write_rows
    w.invoke({"sheet": "Inventory", "rows": [{"Item": "Rice", "Quantity": 5, "Unit": "lb"}],
              "match_column": "Item"})
    out = w.invoke({"sheet": "Inventory", "rows": [{"Item": "rice", "Quantity": 3}], "match_column": "Item"})
    assert "0 added, 1 updated" in out
    rows = json.loads(planner_tools.workbook_read_sheet.invoke({"sheet": "Inventory"}))
    assert len(rows) == 1 and rows[0]["Quantity"] == 3

    bad = w.invoke({"sheet": "Inventory", "rows": [{"Nope": 1}]})
    assert "Unknown columns" in bad


# ── security ──────────────────────────────────────────────
def test_scan_flags_violations_and_error_rates():
    entries = ([{"agent": "email_manager", "event": "tool_call", "tool": "gmail_x"}] * 2
               + [{"agent": "email_manager", "event": "error", "tool": "gmail_x", "detail": "401"}] * 2
               + [{"agent": "weekly_planner", "event": "violation", "tool": "gmail_send", "detail": "nope"}])
    kinds = {f["kind"] for f in security_tools.scan(entries)["findings"]}
    assert {"access_violation", "error_rate", "bug"} <= kinds


def test_raise_and_list_alerts(isolated_data):
    security_tools.raise_alert.invoke({"severity": "high", "title": "t", "detail": "d"})
    assert len(json.loads(security_tools.list_alerts.invoke({}))) == 1
    assert "severity must be" in security_tools.raise_alert.invoke(
        {"severity": "meh", "title": "t", "detail": "d"})
