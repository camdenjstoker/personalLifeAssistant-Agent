"""Local tools for the calendar_manager.

Optional read-only calendar feeds come from iCal links in .env, for calendars that aren't
reachable another way (e.g. a ward calendar): FEED_CHURCH=...  FEED_FAMILY=...
Canvas is read through its API instead (canvas_tools.py). Feed URLs contain secret
tokens, so tools only ever show the feed NAME, never the URL.

Writes go only to the personal Google Calendar through the gcal MCP server (approval-gated).
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..settings import paths, timezone_name
from .common import now_local


def _feeds() -> dict[str, str]:
    return {k[5:].lower(): v for k, v in os.environ.items() if k.startswith("FEED_") and v}


@tool
def list_feeds() -> str:
    """List configured read-only calendar feeds by name (e.g. canvas, church, work, family)."""
    names = sorted(_feeds())
    return json.dumps(names) if names else "No feeds configured. Add FEED_<NAME>=<ics url> to .env."


@tool
def fetch_feed_events(feed: str, days: int = 7) -> str:
    """Fetch events from a named iCal feed for the next N days (max 31). Returns JSON list
    of {title, start, end, all_day, location}. Use list_feeds to see names."""
    import httpx
    import icalendar
    import recurring_ical_events

    url = _feeds().get(feed.lower())
    if not url:
        return f"Unknown feed '{feed}'. Known: {sorted(_feeds())}"
    tz = ZoneInfo(timezone_name())
    start = now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=max(1, min(days, 31)))
    resp = httpx.get(url, timeout=20, follow_redirects=True)
    resp.raise_for_status()
    cal = icalendar.Calendar.from_ical(resp.content)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        s, e = ev.get("DTSTART").dt, (ev.get("DTEND") or ev.get("DTSTART")).dt
        all_day = not isinstance(s, datetime)
        if not all_day:
            s, e = s.astimezone(tz), e.astimezone(tz)
        out.append({"title": str(ev.get("SUMMARY", "")), "start": s.isoformat(),
                    "end": e.isoformat(), "all_day": all_day,
                    "location": str(ev.get("LOCATION", "")) or None, "feed": feed.lower()})
    out.sort(key=lambda x: x["start"])
    return json.dumps(out, indent=1)


class Task(BaseModel):
    title: str
    minutes: int = Field(ge=5, le=480)
    priority: int = Field(default=3, ge=1, le=4)
    due: str | None = None


class Busy(BaseModel):
    start: str = Field(description="ISO datetime")
    end: str = Field(description="ISO datetime")
    title: str = ""


def _parse(ts: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)


def plan_blocks(tasks: list[dict[str, Any]], busy: list[dict[str, Any]], day: date,
                day_start: str = "08:00", day_end: str = "21:00",
                buffer_minutes: int = 10, tz_name: str | None = None) -> dict[str, Any]:
    """Pure greedy scheduler (unit-tested): highest priority, then earliest due, then
    longest first, into the earliest free gap that fits."""
    tz = ZoneInfo(tz_name or timezone_name())
    open_t = datetime.combine(day, time.fromisoformat(day_start), tz)
    close_t = datetime.combine(day, time.fromisoformat(day_end), tz)
    buf = timedelta(minutes=buffer_minutes)
    taken = sorted((_parse(b["start"], tz) - buf, _parse(b["end"], tz) + buf) for b in busy)
    order = sorted(tasks, key=lambda t: (t.get("priority", 3), t.get("due") or "9999",
                                         -t["minutes"]))
    scheduled, unscheduled = [], []
    for t in order:
        need = timedelta(minutes=t["minutes"])
        cursor, placed = open_t, None
        for b_start, b_end in sorted(taken):
            if b_start - cursor >= need:
                placed = cursor
                break
            cursor = max(cursor, b_end)
        if placed is None and close_t - cursor >= need:
            placed = cursor
        if placed is None or placed + need > close_t:
            unscheduled.append(t)
            continue
        scheduled.append({"title": t["title"], "start": placed.isoformat(),
                          "end": (placed + need).isoformat(), "priority": t.get("priority", 3)})
        taken.append((placed, placed + need + buf))
    scheduled.sort(key=lambda s: s["start"])
    return {"date": day.isoformat(), "scheduled": scheduled, "unscheduled": unscheduled}


@tool
def plan_time_blocks(tasks: list[Task], busy: list[Busy], date_iso: str = "",
                     day_start: str = "08:00", day_end: str = "21:00",
                     buffer_minutes: int = 10) -> str:
    """Propose time blocks for tasks around busy events on one day. Returns JSON with
    'scheduled' and 'unscheduled'. This is a PROPOSAL — it creates nothing."""
    day = date.fromisoformat(date_iso) if date_iso else now_local().date()
    as_dicts = lambda xs: [x.model_dump() if isinstance(x, BaseModel) else dict(x) for x in xs]
    return json.dumps(plan_blocks(as_dicts(tasks), as_dicts(busy), day, day_start, day_end,
                                  buffer_minutes), indent=1)


@tool
def save_schedule(date_iso: str, markdown: str) -> str:
    """Save the day's proposed or confirmed schedule to data/schedules/<date>.md."""
    p = paths()
    p.schedules.mkdir(parents=True, exist_ok=True)
    date.fromisoformat(date_iso)  # validate
    (p.schedules / f"{date_iso}.md").write_text(markdown, encoding="utf-8")
    return f"Saved data/schedules/{date_iso}.md"


TOOLS = [list_feeds, fetch_feed_events, plan_time_blocks, save_schedule]
