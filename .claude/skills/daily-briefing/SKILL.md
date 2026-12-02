---
name: daily-briefing
description: Use to run or debug the morning pipeline — security check → email triage (Gmail + Outlook) → daily to-do list → calendar time-blocking → briefing. Load when the owner says "run my day", "daily briefing", "triage my inbox", or asks why today's to-do/schedule looks wrong.
---

# Daily briefing

> The constitution (AGENTS.md) binds you: approvals are the owner's, secrets never enter context.

## Run it

**In this Claude Code session**, act as the orchestrator and delegate in order:
`security-officer` (quick 24h check), then `email-manager` (triage, save today's to-do),
then `calendar-manager` (read the to-do, propose time blocks), then brief the owner.
Approval prompts come up as Claude Code permission prompts.

| Other ways | Command |
|---|---|
| Launcher window | `uv run lifeassist gui` → **Daily briefing** |
| New terminal session | `claude --agent orchestrator "Run the daily briefing"` |
| LangGraph runtime (API key) | `uv run lifeassist daily` |

The full prompt is `QUICK_ACTIONS["daily"]` in `lib/lifeassist/session.py`.
Order matters: security → email (saves `data/todo/<date>.json`) → calendar (reads it).

## Outputs

- `data/todo/<date>.md|json` — to-do list (email_manager)
- `data/schedules/<date>.md` — time-block proposal (calendar_manager)
- `data/logs/activity.md` — orchestrator log; `data/logs/audit.jsonl` — every tool call

## Debugging

1. `uv run lifeassist doctor` — MCP servers active? feeds configured? chain OK?
2. Wrong category → fix `config/categories.yaml` (deterministic first pass) and add a test case
   in `tests/test_tools.py`. Don't patch the prompt for what a rule can fix.
3. Wrong time blocks → `plan_blocks` in `lib/lifeassist/tools/calendar_tools.py` is pure; reproduce in a test.
4. Behavior/tone → edit the spec in `lib/agents/<agent>.md`.
5. Claude Code runtime: the audit log (`agent` = subagent name, `orchestrator` for the main
   session) shows every MCP call and every denial. LangGraph runtime: LangSmith, tag `daily`.
6. A subagent says a server's tools are missing → `doctor`: is it approved in
   `config/mcp_servers.json`, and did the owner approve the project's MCP servers in Claude Code?

## Scheduling (Windows)

Hands-off runs use Claude Code's non-interactive mode, where anything needing approval
is refused rather than prompted. Task Scheduler → Daily 6:30 AM → Start a program `claude`, arguments
`-p --agent orchestrator "Run the daily briefing"`, start in the repo folder. Open the
project interactively once first so its MCP servers and hooks are trusted.
