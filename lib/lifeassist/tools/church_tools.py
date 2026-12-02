"""Church tools — official sources of The Church of Jesus Christ of Latter-day Saints only.

The Come, Follow Me schedule is copied from the Church's manual on churchofjesuschrist.org
into config/come_follow_me/<year>.yaml (the `source` URL is in each file). Add next year's
file from the official manual when it's published; the tool never guesses a reading.
"""
from __future__ import annotations

import json
from datetime import date

import yaml
from langchain_core.tools import tool

from ..settings import paths
from .common import now_local

STUDY_HOME = "https://www.churchofjesuschrist.org/study/come-follow-me?lang=eng"


def _schedule(year: int) -> dict | None:
    path = paths().config / "come_follow_me" / f"{year}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None


def week_for(day: date) -> dict | None:
    for year in (day.year, day.year + 1):  # the first week of a year can start in late December
        sched = _schedule(year)
        if not sched:
            continue
        for week in sched["weeks"]:
            if date.fromisoformat(week["start"]) <= day <= date.fromisoformat(week["end"]):
                return {"course": sched["course"], "week": f"{week['start']} to {week['end']}",
                        "reading": week["reading"], "manual": sched["source"]}
    return None


@tool
def come_follow_me_week(date_iso: str = "") -> str:
    """This week's (or a given date's) Come, Follow Me reading from the Church's official
    schedule, for planning family scripture study. Returns {course, week, reading, manual}."""
    day = date.fromisoformat(date_iso) if date_iso else now_local().date()
    found = week_for(day)
    if found is None:
        return (f"No official Come, Follow Me schedule is loaded for {day.isoformat()}. Ask the "
                f"owner to check {STUDY_HOME}; don't guess the reading.")
    return json.dumps(found)


TOOLS = [come_follow_me_week]
