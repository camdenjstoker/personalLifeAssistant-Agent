"""Read-only Canvas tools (assignments, quizzes, due dates) via the Canvas REST API.

    CANVAS_BASE_URL=https://byui.instructure.com     CANVAS_API_TOKEN=...   (in .env)

Only `/users/self` and `/planner` endpoints are called, so even a token from an account
with a TA or instructor role is used for the owner's own coursework, never for student
records. The token never appears in tool output, errors, or the audit log.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from langchain_core.tools import tool

from ..settings import timezone_name
from .common import now_local


def _tz() -> ZoneInfo:
    return ZoneInfo(os.environ.get("CANVAS_TIMEZONE") or timezone_name())


def _config() -> tuple[str, str] | str:
    """(base_url, token), or a plain-language reason Canvas isn't available."""
    if os.environ.get("CANVAS_MODE", "online").lower() == "offline":
        return ("Canvas is in offline mode (CANVAS_MODE=offline). The team reads Canvas "
                "through the API only; set CANVAS_MODE=online and CANVAS_API_TOKEN in .env.")
    base, token = os.environ.get("CANVAS_BASE_URL", "").rstrip("/"), os.environ.get("CANVAS_API_TOKEN", "")
    if not base or not token:
        return "Canvas isn't configured. Add CANVAS_BASE_URL and CANVAS_API_TOKEN to .env."
    return base, token


def _get_all(path: str, params: dict[str, Any]) -> list[dict[str, Any]] | str:
    import httpx

    cfg = _config()
    if isinstance(cfg, str):
        return cfg
    base, token = cfg
    url: str | None = f"{base}/api/v1{path}"
    query: dict[str, Any] | None = params
    items: list[dict[str, Any]] = []
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=20) as client:
        for _ in range(20):  # pagination guard
            if url is None:
                break
            # The `next` link already carries the full query; passing params again would replace it.
            resp = client.get(url, params=query) if query is not None else client.get(url)
            if resp.status_code == 401:
                return "Canvas rejected the token (401). Generate a new one in Canvas → Account → Settings."
            if resp.status_code >= 400:
                return f"Canvas returned HTTP {resp.status_code} for {path}."
            data = resp.json()
            items.extend(data if isinstance(data, list) else [data])
            url, query = resp.links.get("next", {}).get("url"), None
    return items


def _local(ts: str | None) -> str | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(_tz()).isoformat(timespec="minutes")


def _past(ts: str | None) -> bool:
    return bool(ts) and datetime.fromisoformat(ts.replace("Z", "+00:00")) < datetime.now().astimezone()


def is_locked(item: dict[str, Any]) -> bool:
    """The professor has closed it: Canvas says it's locked for the owner, or its
    "available until" (lock_at) date has passed. Nothing can be turned in any more."""
    return bool(item.get("locked_for_user")) or _past(item.get("lock_at"))


def summarize_planner_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        p = it.get("plannable") or {}
        sub = it.get("submissions") if isinstance(it.get("submissions"), dict) else {}
        if not sub.get("submitted") and is_locked(p):
            continue  # closed by the professor — not actionable
        out.append({
            "course": it.get("context_name"),
            "type": it.get("plannable_type"),
            "title": p.get("title") or p.get("name"),
            "due": _local(p.get("due_at") or it.get("plannable_date")),
            "points": p.get("points_possible"),
            "submitted": bool(sub.get("submitted")),
            "missing": bool(sub.get("missing")),
            "late": bool(sub.get("late")),
            "url": it.get("html_url"),
        })
    return sorted(out, key=lambda x: x["due"] or "")


@tool
def canvas_upcoming(days: int = 7) -> str:
    """Canvas assignments, quizzes, discussions, and course events due in the next N days
    (max 60), across all of the owner's courses. Returns JSON list of {course, type, title,
    due (local time), points, submitted, missing, late, url}. Read-only."""
    start = now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=max(1, min(days, 60)))
    items = _get_all("/planner/items", {"start_date": start.isoformat(), "end_date": end.isoformat(),
                                        "per_page": 100})
    if isinstance(items, str):
        return items
    return json.dumps(summarize_planner_items(items), indent=1)


@tool
def canvas_missing() -> str:
    """Past-due Canvas assignments the owner hasn't submitted AND can still turn in.
    Assignments the professor has locked are dropped (only counted), because nothing
    can be done about them. Returns {"missing": [...], "locked_dropped": N}. Read-only."""
    items = _get_all("/users/self/missing_submissions", {"include[]": "course", "per_page": 100})
    if isinstance(items, str):
        return items
    open_items = [a for a in items if not is_locked(a)]
    out = [{"course": (a.get("course") or {}).get("name"), "title": a.get("name"),
            "due": _local(a.get("due_at")), "points": a.get("points_possible"), "url": a.get("html_url")}
           for a in open_items]
    return json.dumps({"missing": sorted(out, key=lambda x: x["due"] or ""),
                       "locked_dropped": len(items) - len(open_items)}, indent=1)


TOOLS = [canvas_upcoming, canvas_missing]
