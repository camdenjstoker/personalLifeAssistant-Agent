"""Local tools for the email_manager. Mail access itself comes from the Gmail/Outlook MCP servers."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

import yaml
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..settings import paths
from .common import now_local

CATEGORIES = ("School", "Work", "Church", "Family", "Bills", "Spam", "Other")


@lru_cache(maxsize=1)
def _rules() -> dict[str, Any]:
    return yaml.safe_load((paths().config / "categories.yaml").read_text(encoding="utf-8"))


def classify(sender: str, subject: str, snippet: str = "") -> dict[str, Any]:
    """Pure function behind categorize_email (unit-tested)."""
    rules = _rules()
    s_from = sender.lower()
    s_text = f"{subject} {snippet}".lower()
    best, best_score = "Other", 0
    for cat, cfg in (rules.get("categories") or {}).items():
        score = 3 * sum(1 for d in cfg.get("senders") or [] if d and d.lower() in s_from)
        score += sum(1 for k in cfg.get("keywords") or [] if k.lower() in s_text)
        if score > best_score:
            best, best_score = cat, score
    priority = (rules.get("default_priority") or {}).get(best, 3)
    for level in sorted((rules.get("priority_keywords") or {}), key=int):
        if any(k.lower() in s_text for k in rules["priority_keywords"][level]):
            priority = min(priority, int(level))
            break
    if best == "Spam":
        priority = 4
    return {"category": best, "priority": priority, "confidence": min(1.0, best_score / 4)}


@tool
def categorize_email(sender: str, subject: str, snippet: str = "") -> str:
    """Rule-based first pass: returns category (School/Work/Church/Family/Bills/Spam/Other),
    priority 1-4 (1 = do today, 4 = no action), and a confidence. Override it when your own
    reading of the email clearly disagrees, and say why."""
    return json.dumps(classify(sender, subject, snippet))


class TodoItem(BaseModel):
    title: str = Field(description="Short action, verb first: 'Pay Rocky Mountain Power bill'")
    category: str = Field(description="School | Work | Church | Family | Bills | Other")
    priority: int = Field(ge=1, le=4, description="1 = must do today ... 4 = optional")
    est_minutes: int = Field(default=15, ge=5, le=480)
    due: str | None = Field(default=None, description="ISO date/time if the email states one")
    source: str = Field(default="", description="'gmail:<id>' or 'outlook:<id>' — no message bodies")


@tool
def save_daily_todo(items: list[TodoItem], notes: str = "") -> str:
    """Save today's to-do list (built from email) to data/todo/<date>.json and .md.
    The calendar_manager reads this to time-block the day. Overwrites today's list —
    include everything still open."""
    p = paths()
    p.todo.mkdir(parents=True, exist_ok=True)
    day = now_local().date().isoformat()
    rows = [i.model_dump() if isinstance(i, BaseModel) else TodoItem(**i).model_dump() for i in items]
    rows.sort(key=lambda r: (r["priority"], r["category"]))
    (p.todo / f"{day}.json").write_text(json.dumps({"date": day, "items": rows, "notes": notes},
                                                  indent=2), encoding="utf-8")
    md = [f"# To-do — {day}", ""]
    for cat in CATEGORIES:
        group = [r for r in rows if r["category"] == cat]
        if not group:
            continue
        md.append(f"## {cat}")
        md += [f"- [ ] (P{r['priority']}, ~{r['est_minutes']}m) {r['title']}"
               + (f" — due {r['due']}" if r.get("due") else "") for r in group]
        md.append("")
    if notes:
        md += ["## Notes", notes, ""]
    (p.todo / f"{day}.md").write_text("\n".join(md), encoding="utf-8")
    return f"Saved {len(rows)} items to data/todo/{day}.md"


@tool
def read_daily_todo(date: str = "") -> str:
    """Read the to-do list for a date (YYYY-MM-DD; default today). Returns JSON."""
    day = date or now_local().date().isoformat()
    f = paths().todo / f"{day}.json"
    return f.read_text(encoding="utf-8") if f.exists() else json.dumps({"date": day, "items": []})


_MAILTO = re.compile(r"<mailto:([^>]+)>", re.I)
_HTTP = re.compile(r"<(https?://[^>]+)>", re.I)


@tool
def plan_unsubscribe(sender: str, list_unsubscribe_header: str = "",
                     list_unsubscribe_post_header: str = "") -> str:
    """Build a SAFE unsubscribe plan for a sender from its List-Unsubscribe headers.
    Does not act. Prefers RFC 8058 one-click (POST) or mailto; flags plain links,
    which can be phishing — those are presented to the owner, never clicked by an agent."""
    plan: dict[str, Any] = {"sender": sender, "options": [], "fallback": None}
    one_click = "list-unsubscribe=one-click" in list_unsubscribe_post_header.lower()
    for url in _HTTP.findall(list_unsubscribe_header):
        plan["options"].append({"method": "https-one-click" if one_click else "https-link",
                                "target_domain": re.sub(r"^https?://([^/]+).*", r"\1", url),
                                "safe_for_agent": False,
                                "why": "owner should open/confirm; links can be spoofed"})
    for addr in _MAILTO.findall(list_unsubscribe_header):
        plan["options"].append({"method": "mailto", "target": addr.split("?")[0],
                                "safe_for_agent": True,
                                "why": "send an unsubscribe email (requires owner approval)"})
    if not plan["options"]:
        plan["fallback"] = ("No List-Unsubscribe header. Propose a mail filter/rule that "
                            "archives this sender, or mark as spam (both need approval).")
    return json.dumps(plan, indent=2)


TOOLS = [categorize_email, save_daily_todo, read_daily_todo, plan_unsubscribe]
