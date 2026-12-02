"""Front-end-neutral pieces shared by the CLI and the launcher window.

    QUICK_ACTIONS   the daily / weekly / security prompts (same text for both runtimes)
    run_turn()      LangGraph runtime: one owner message → reply, resolving approval
                    pauses through an `ask(request) -> answer` callback (sync or async)
    status_lines()  the `doctor` report as text lines (prints no secrets)
"""
from __future__ import annotations

import inspect
import os
import shutil
from collections.abc import Awaitable, Callable
from typing import Any

from .settings import load_env, paths

Answer = dict[str, Any]
Ask = Callable[[dict[str, Any]], Answer | Awaitable[Answer]]

QUICK_ACTIONS = {
    "daily": """Run the daily briefing:
1. security_officer: quick check — verify the audit chain and scan the last 24h; raise alerts for anything new.
2. email_manager: triage new mail in Gmail and Outlook since yesterday, categorize (School, Work, Church, Family, Bills), build and save today's to-do list, and list spam senders with an unsubscribe plan (do not unsubscribe yet).
3. calendar_manager: pull today's events from Google Calendar, Outlook, and every feed (Canvas, church, work, family), then propose time blocks for today's to-do items. Save the proposal; only create events I approve.
Finish with one short briefing for me: alerts, top priorities, today's schedule, and what needs my approval.""",
    "weekly": """Run the weekly planning session with weekly_planner (use calendar_manager for next week's events if needed):
report on last week, upcoming bills, a meal plan + shopping list from inventory, personal and family goals,
family accountability check-ins, and a family scripture study schedule. Save the weekly report.
Propose workbook changes and wait for my approval before writing them.""",
    "security": """Have security_officer run a full sweep of the last 7 days: verify the audit chain,
scan for access violations, bursts, error rates, and bugs; raise alerts as needed; report back.""",
}


def message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return str(content)


async def run_turn(app: Any, user_text: str, thread_id: str, *, tag: str, ask: Ask) -> str:
    """Send one message to the orchestrator; every approval interrupt goes to `ask`."""
    from langgraph.types import Command

    config = {"configurable": {"thread_id": thread_id}, "run_name": f"lifeassist:{tag}",
              "tags": ["lifeassist", tag], "metadata": {"entrypoint": tag},
              "recursion_limit": 80}
    result = await app.ainvoke({"messages": [{"role": "user", "content": user_text}]}, config)
    while result.get("__interrupt__"):
        answers: dict[str, Answer] = {}
        for intr in result["__interrupt__"]:
            answer = ask(intr.value)
            answers[intr.id] = await answer if inspect.isawaitable(answer) else answer
        resume = next(iter(answers.values())) if len(answers) == 1 else answers
        result = await app.ainvoke(Command(resume=resume), config)
    return message_text(result["messages"][-1])


def status_lines() -> tuple[list[str], bool]:
    """The configuration report shown by `lifeassist doctor` and the window's Status tab."""
    from .audit_log import AuditLog
    from .mcp import read_config
    from .tools.security_tools import open_alerts

    load_env()
    p = paths()
    ok = True
    out = ["== Runtime",
           f"  Claude Code (default)  {'claude CLI found' if shutil.which('claude') else 'claude CLI MISSING'}",
           f"  LangGraph (optional)   "
           f"{'ANTHROPIC_API_KEY set' if os.environ.get('ANTHROPIC_API_KEY') else 'off — no ANTHROPIC_API_KEY (not needed for Claude Code)'}"]
    ok &= bool(shutil.which("claude"))
    out.append("== Keys")
    for key in ("LANGSMITH_API_KEY", "CONTEXT7_API_KEY", "GOOGLE_OAUTH_CLIENT_ID"):
        out.append(f"  {key:<22} {'set' if os.environ.get(key) else 'MISSING'}")
    tracing = os.environ.get("LANGSMITH_TRACING", "false").lower() == "true"
    if os.environ.get("ANTHROPIC_API_KEY"):
        out.append(f"  LangSmith tracing      "
                   f"{'ON → project ' + os.environ.get('LANGSMITH_PROJECT', 'default') if tracing else 'off'}")
    out.append("== MCP servers")
    _, statuses = read_config(p.config / "mcp_servers.json", create_dirs=False)
    out += [f"  {st.name:<15} {st.state}" for st in statuses]
    out.append(f"  launchers: uvx {'ok' if shutil.which('uvx') else 'MISSING'} · "
               f"npx {'ok' if shutil.which('npx') else 'MISSING (install Node.js 24+)'}")
    out.append("== Accounts")
    for label, key in (("personal (Google)", "USER_GOOGLE_EMAIL"), ("school (Microsoft)", "SCHOOL_MICROSOFT_EMAIL"),
                       ("work (Microsoft)", "WORK_MICROSOFT_EMAIL"), ("work (Google)", "WORK_GOOGLE_EMAIL")):
        out.append(f"  {label:<20} {'set' if os.environ.get(key) else 'not set'}")
    canvas = bool(os.environ.get("CANVAS_API_TOKEN") and os.environ.get("CANVAS_BASE_URL"))
    out.append(f"  Canvas API           {'configured' if canvas else 'not configured'}")
    out.append("== Calendar feeds (optional iCal links)")
    feeds = sorted(k[5:].lower() for k, v in os.environ.items() if k.startswith("FEED_") and v)
    out.append(f"  {', '.join(feeds) if feeds else 'none (add FEED_CANVAS=... etc. to .env)'}")
    out.append("== Workbook")
    out.append(f"  {'found' if p.workbook.exists() else 'not found — run: uv run lifeassist init-workbook'}")
    out.append("== Audit log")
    chain_ok, msg = AuditLog(p.audit_log).verify_chain()
    ok &= chain_ok
    out.append(f"  {'OK ' if chain_ok else 'FAIL'} {msg}")
    out.append(f"  open alerts: {len(open_alerts())}")
    return out, ok
