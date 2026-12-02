"""`lifeassist` command line.

Claude Code runtime (default — runs on your Claude plan, no API key):
    lifeassist gui             open the launcher window (starts Claude Code sessions)
    lifeassist sync-agents     regenerate .claude/agents/*.md and .mcp.json from specs/config
    lifeassist mcp-serve       the team's own tools as an MCP server   (used by .mcp.json)
    lifeassist mcp-run NAME    start an approved stdio MCP server      (used by .mcp.json)
    lifeassist mcp-headers NAME  auth headers for an approved HTTP MCP server (headersHelper)
    lifeassist mcp-login NAME  one-time Microsoft 365 sign-in (school_outlook / work_outlook)

LangGraph runtime (needs ANTHROPIC_API_KEY):
    lifeassist chat            talk to the orchestrator in this terminal
    lifeassist daily           morning pipeline (email → to-do → time blocks → security check)
    lifeassist weekly          weekly planning session
    lifeassist security        security sweep

Both:
    lifeassist doctor          config / MCP / workbook / tracing check (prints no secrets)
    lifeassist init-workbook   create the family planner workbook template

`--unattended` (daily/weekly/security) auto-DECLINES every approval request, so a
scheduled run can never send, delete, or change anything; declined actions show up in
the run output and activity log for you to redo interactively.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from typing import Any

from .session import QUICK_ACTIONS, run_turn, status_lines
from .settings import force_utf8_console, load_env, paths, refresh_windows_path


def _ask_owner(request: dict[str, Any], unattended: bool) -> dict[str, Any]:
    print("\n" + "─" * 60)
    print(f"APPROVAL NEEDED — {request.get('agent')} → {request.get('tool')}")
    print(f"why gated: {request.get('reason')}")
    print("arguments:")
    print(json.dumps(request.get("args", {}), indent=2, default=str)[:3000])
    if unattended:
        print("→ unattended run: auto-declined (redo interactively if wanted)")
        return {"approved": False, "note": "unattended run — owner will review later"}
    answer = input("Approve? [y/N] (or type a note to decline with feedback): ").strip()
    if answer.lower() in {"y", "yes"}:
        return {"approved": True}
    return {"approved": False, "note": answer if answer.lower() not in {"", "n", "no"} else None}


async def _session(prompt: str | None, tag: str, unattended: bool) -> None:
    from .graph import build_team

    app, statuses = await build_team()
    for st in statuses:
        if st.error:
            print(f"[warn] MCP server '{st.name}' failed to load: {st.error}")
    thread = f"{tag}-{uuid.uuid4().hex[:8]}"

    def ask(req: dict[str, Any]) -> dict[str, Any]:
        return _ask_owner(req, unattended)

    if prompt:
        print(await run_turn(app, prompt, thread, tag=tag, ask=ask))
        return
    print("Life Assistant — talk to the orchestrator. Ctrl+C or 'exit' to quit.\n")
    while True:
        try:
            text = input("you › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.lower() in {"exit", "quit"}:
            return
        if text:
            print("\norchestrator ›", await run_turn(app, text, thread, tag=tag, ask=ask), "\n")


def doctor(show_tools: bool = False) -> int:
    lines, ok = status_lines()
    print("\n".join(lines))
    if show_tools:
        asyncio.run(_print_tool_matrix())
    return 0 if ok else 1


async def _print_tool_matrix() -> None:
    """Every tool (local + active MCP) × every agent → allow / APPROVE / ·(deny)."""
    from .audit_log import AuditLog
    from .graph import ORCHESTRATOR, WORKERS
    from .mcp import load_mcp_tools
    from .policy import Decision, Policy
    from .tools import local_tools

    p = paths()
    policy = Policy.load(p.config / "policy.yaml")
    mcp_tools, _ = await load_mcp_tools(p.config / "mcp_servers.json", AuditLog(p.audit_log))
    agents = (ORCHESTRATOR, *WORKERS)
    mark = {Decision.ALLOW: "allow", Decision.APPROVE: "APPROVE", Decision.DENY: "·"}
    print("\n== Tool permissions (· = denied)")
    print(f"  {'tool':<38}" + "".join(f"{a[:12]:>14}" for a in agents))
    for t in sorted([*local_tools(), *mcp_tools], key=lambda t: t.name):
        row = "".join(f"{mark[policy.decide(a, t.name)[0]]:>14}" for a in agents)
        print(f"  {t.name[:38]:<38}{row}")


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    refresh_windows_path()
    parser = argparse.ArgumentParser(prog="lifeassist", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    doc = sub.add_parser("doctor")
    doc.add_argument("--tools", action="store_true", help="print the tool × agent permission matrix")
    sub.add_parser("gui", help="open the launcher window")
    sa = sub.add_parser("sync-agents", help="regenerate Claude Code subagents and .mcp.json")
    sa.add_argument("--check", action="store_true", help="only report whether files are stale")
    sub.add_parser("mcp-serve", help="serve the team's local tools over MCP (stdio)")
    for name in ("mcp-run", "mcp-headers", "mcp-login"):
        sub.add_parser(name).add_argument("server")
    sub.add_parser("chat")
    for name in ("daily", "weekly", "security"):
        sp = sub.add_parser(name)
        sp.add_argument("--unattended", action="store_true",
                        help="auto-decline approvals (for scheduled runs)")
    wb = sub.add_parser("init-workbook")
    wb.add_argument("--force", action="store_true", help="overwrite an existing workbook")
    args = parser.parse_args(argv)

    if args.cmd == "doctor":
        return doctor(show_tools=args.tools)
    if args.cmd == "gui":
        from .gui import main as gui_main
        return gui_main()
    if args.cmd in ("sync-agents", "mcp-serve", "mcp-run", "mcp-headers", "mcp-login"):
        from . import claude_code as cc
        if args.cmd == "sync-agents":
            return cc.sync_agents(check=args.check)
        if args.cmd == "mcp-serve":
            return cc.mcp_serve()
        handler = {"mcp-run": cc.mcp_run, "mcp-headers": cc.mcp_headers, "mcp-login": cc.mcp_login}
        return handler[args.cmd](args.server)
    if args.cmd == "init-workbook":
        from .tools.planner_tools import create_template
        load_env()
        print(create_template(force=args.force))
        return 0
    prompt = QUICK_ACTIONS.get(args.cmd)
    asyncio.run(_session(prompt, args.cmd, getattr(args, "unattended", False)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
