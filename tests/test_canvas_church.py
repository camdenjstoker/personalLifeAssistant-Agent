"""Canvas API tools and the official Come, Follow Me schedule — offline (mocked HTTP)."""
import json
from datetime import date

import httpx
import pytest
from lifeassist.tools import canvas_tools, church_tools

TOKEN = "10706~test-token-never-shown"


@pytest.fixture
def canvas_env(monkeypatch):
    monkeypatch.setenv("CANVAS_BASE_URL", "https://byui.instructure.com")
    monkeypatch.setenv("CANVAS_API_TOKEN", TOKEN)
    monkeypatch.setenv("CANVAS_TIMEZONE", "America/Denver")
    monkeypatch.setenv("CANVAS_MODE", "online")


def _mock_canvas(monkeypatch, handler):
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_upcoming_paginates_and_converts_to_local_time(canvas_env, monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert request.url.path == "/api/v1/planner/items"
        if "page=2" in str(request.url):
            return httpx.Response(200, json=[{
                "context_name": "CSE 310", "plannable_type": "quiz", "html_url": "/q/1",
                "plannable": {"title": "Quiz 4", "due_at": "2026-12-03T06:59:00Z", "points_possible": 10},
                "submissions": {"submitted": False, "missing": False}}])
        return httpx.Response(200, json=[{
            "context_name": "CSE 310", "plannable_type": "assignment", "html_url": "/a/1",
            "plannable": {"title": "Lab 7", "due_at": "2026-12-02T06:59:00Z", "points_possible": 50},
            "submissions": {"submitted": True}}],
            headers={"Link": '<https://byui.instructure.com/api/v1/planner/items?page=2>; rel="next"'})

    _mock_canvas(monkeypatch, handler)
    out = json.loads(canvas_tools.canvas_upcoming.invoke({"days": 7}))
    assert [i["title"] for i in out] == ["Lab 7", "Quiz 4"]
    assert out[0]["due"] == "2026-12-01T23:59-07:00"      # Mountain time, same weekday as Canvas shows
    assert out[0]["submitted"] is True and len(seen) == 2


def test_locked_missing_work_is_dropped(canvas_env, monkeypatch):
    """Owner rule: if the professor locked it, it can't be turned in, so it's not a to-do."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[
            {"name": "Still open", "due_at": "2026-11-20T06:59:00Z", "lock_at": None},
            {"name": "Locked flag", "due_at": "2026-11-10T06:59:00Z", "locked_for_user": True},
            {"name": "Closed date", "due_at": "2026-11-01T06:59:00Z", "lock_at": "2026-11-08T06:59:00Z"},
            {"name": "Closes later", "due_at": "2026-11-25T06:59:00Z", "lock_at": "2099-01-01T00:00:00Z"},
        ])
    _mock_canvas(monkeypatch, handler)
    out = json.loads(canvas_tools.canvas_missing.invoke({}))
    assert [m["title"] for m in out["missing"]] == ["Still open", "Closes later"]
    assert out["locked_dropped"] == 2


def test_locked_unsubmitted_planner_items_are_dropped():
    items = canvas_tools.summarize_planner_items([
        {"plannable": {"title": "Locked", "lock_at": "2020-01-01T00:00:00Z"}, "submissions": {"submitted": False}},
        {"plannable": {"title": "Done", "lock_at": "2020-01-01T00:00:00Z"}, "submissions": {"submitted": True}},
        {"plannable": {"title": "Open"}, "submissions": {"submitted": False}},
    ])
    assert sorted(i["title"] for i in items) == ["Done", "Open"]


def test_errors_never_leak_the_token(canvas_env, monkeypatch):
    _mock_canvas(monkeypatch, lambda r: httpx.Response(401, json={"errors": "bad token"}))
    msg = canvas_tools.canvas_missing.invoke({})
    assert "401" in msg and TOKEN not in msg


@pytest.mark.parametrize("env,expected", [
    ({"CANVAS_MODE": "offline"}, "offline mode"),
    ({"CANVAS_API_TOKEN": ""}, "isn't configured"),
])
def test_unconfigured_canvas_explains_itself(canvas_env, monkeypatch, env, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert expected in canvas_tools.canvas_upcoming.invoke({"days": 3})


@pytest.mark.parametrize("day,reading", [
    ("2026-11-30", "Micah; Nahum; Habakkuk; Zephaniah"),
    ("2026-12-06", "Micah; Nahum; Habakkuk; Zephaniah"),
    ("2026-04-05", "Easter"),
    ("2025-12-30", "Introduction to the Old Testament"),   # 2026 manual starts in December 2025
])
def test_come_follow_me_official_schedule(day, reading):
    week = church_tools.week_for(date.fromisoformat(day))
    assert week["reading"] == reading
    assert week["manual"].startswith("https://www.churchofjesuschrist.org/")


def test_come_follow_me_never_guesses_beyond_loaded_years():
    assert church_tools.week_for(date(2026, 12, 29)) is None
    msg = church_tools.come_follow_me_week.invoke({"date_iso": "2027-02-01"})
    assert "don't guess" in msg and "churchofjesuschrist.org" in msg


def test_schedule_has_no_gaps_or_overlaps():
    import yaml
    from lifeassist.settings import paths
    weeks = yaml.safe_load((paths().config / "come_follow_me" / "2026.yaml").read_text(encoding="utf-8"))["weeks"]
    for prev, cur in zip(weeks, weeks[1:], strict=False):
        assert (date.fromisoformat(cur["start"]) - date.fromisoformat(prev["end"])).days == 1
    assert len(weeks) == 52 and weeks[-1]["reading"] == "Christmas"
