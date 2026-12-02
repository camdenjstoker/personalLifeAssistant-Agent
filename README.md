# personalLifeAssistant-Agent

A supervised team of AI agents that manages one household's email, calendar, daily
to-do list, weekly family planning, and its own security. It is built on
LangChain/LangGraph, traced in LangSmith, and connected to your accounts through MCP
servers.

**The rules every agent follows are in [AGENTS.md](AGENTS.md).** In short, the
orchestrator delegates and never acts itself, anything outward-facing waits for your
approval, and every tool call is written to a tamper-evident log.

## The team

```
you ⇄ orchestrator ──delegates──► email_manager     Gmail + Outlook triage, daily to-do, unsubscribe plans
        (no domain tools,          calendar_manager  Google Calendar ← Canvas/School/Work/Church/Family; time-blocks the to-do list
         keeps the activity log)   weekly_planner    weekly report, bills, meals + inventory, goals, accountability, scripture study (Excel)
                                   security_officer  audit-log integrity, access violations, data hygiene, bugs (read-only + alerts)
```

Each agent's behavior is defined by its spec in [lib/agents/](lib/agents/), and its
permissions are set in [config/policy.yaml](config/policy.yaml).

## MCP connections

| Server | Prefix | Used by | Setup |
|---|---|---|---|
| **Personal** Gmail + Google Calendar ([workspace-mcp](https://github.com/taylorwilsdon/google_workspace_mcp)) | `gmail_`, `gcal_` | email; calendar (**the only calendar the team writes to**) | `USER_GOOGLE_EMAIL` + Google OAuth client in `.env`; browser sign-in on first use |
| **School**: BYU-I Microsoft 365 ([Softeria ms-365-mcp-server](https://github.com/Softeria/ms-365-mcp-server)) | `school_outlook_` | email (mail); calendar (read-only) | `SCHOOL_MICROSOFT_EMAIL`, then `uv run lifeassist mcp-login school_outlook` |
| **Work**: Microsoft 365 *or* Google | `work_outlook_` / `work_google_` | email (mail); calendar (read-only) | set `WORK_MICROSOFT_EMAIL` *or* `WORK_GOOGLE_EMAIL` (the other stays inactive) |
| Canvas API (built in, not MCP) | `canvas_` | email, calendar, planner | `CANVAS_API_TOKEN` + `CANVAS_BASE_URL` |
| Memory ([official](https://github.com/modelcontextprotocol/servers/tree/main/src/memory)) | `memory_` | email, calendar, planner; security read-only | nothing (stored in `data/memory/`) |
| Filesystem ([official](https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem)) | `files_` | planner; security read-only | nothing (sandboxed to `data/documents`, `reports`, `todo`, `schedules`) |
| [LangSmith Remote MCP](https://docs.langchain.com/langsmith/langsmith-remote-mcp) | `langsmith_` | security (read traces) | `LANGSMITH_API_KEY` |
| [Docs by LangChain](https://docs.langchain.com/use-these-docs) | `langchain_docs_` | security (bug diagnosis) | nothing |
| [Context7](https://github.com/upstash/context7) | `context7_` | security (bug diagnosis) | `CONTEXT7_API_KEY` (free) |
| Ward/stake or family calendar (optional) | (iCal links) | calendar | `FEED_CHURCH=…`, `FEED_FAMILY=…` in `.env` |

Church content (meetings, scripture study, teachings) comes only from official sources of
The Church of Jesus Christ of Latter-day Saints. Family scripture study follows the
official *Come, Follow Me* schedule in [config/come_follow_me/](config/come_follow_me/).
2026 is the Old Testament; add each new year's file from churchofjesuschrist.org.

Every server is **enabled but not approved**. A server loads only after you open
[config/mcp_servers.json](config/mcp_servers.json) yourself and set
`"approved_by_owner": true` and `"approved_on": "<date>"` on it. Agents and Claude Code
are blocked from making that edit.

Claude Code gets the same servers through [.mcp.json](.mcp.json), which is generated
from `config/mcp_servers.json`. Each server starts through `lifeassist mcp-run`, which
refuses unless you've approved it and loads its secrets from `.env` itself.

## Setup

1. **Install the tools:** [uv](https://docs.astral.sh/uv/) and
   **[Node.js 24+](https://nodejs.org/)**. Node is needed for the Microsoft 365, memory,
   and filesystem servers. On Windows, run `winget install OpenJS.NodeJS`.
2. `uv sync`
3. Copy `.env.example` to `.env` and fill it in. Agents never read `.env`.
   `ANTHROPIC_API_KEY` is only for the optional LangGraph runtime; leave it blank to run on
   your Claude plan through Claude Code.
4. Approve the servers you want in `config/mcp_servers.json` (see above).
5. Run `uv run lifeassist doctor`. It shows each server as `active`, `needs owner approval`,
   `missing env: …`, or `'npx' not installed`, and it never prints a secret.
   `doctor --tools` prints the full tool × agent permission matrix.
6. Run `uv run lifeassist init-workbook` to create the family Excel workbook template.

## Use

The team runs **inside Claude Code on your Claude plan, so no API key is needed**. The
orchestrator is the main Claude Code session, and the four specialists are Claude Code
subagents generated from the specs. A hook applies `config/policy.yaml` to every tool
call: out-of-lane calls are blocked, sends, deletes, and calendar or file changes show
Claude Code's permission prompt, and everything goes to the audit log.

**The Life Assistant window** is a launcher for those sessions:
- **Daily briefing**, **Weekly planning**, **Security sweep**, and **Open a chat**
  buttons, plus an "Ask the team" box
- a choice of where sessions open:
  - **Terminal**: a new console window running `claude --agent orchestrator` that starts
    right away
  - **VS Code**: a Claude Code tab with the prompt filled in; press Enter
- a **Today** tab (today's to-do list and schedule), a live **Activity** feed from the
  audit log, and a **Status** tab

Open the window by pressing **Ctrl+Alt+Z** from any app, with the Desktop shortcut, with
`uv run lifeassist gui`, or with **Terminal → Run Task → Life Assistant: open window** in
VS Code. Pressing the hotkey again brings the open window to the front instead of
opening a second one. The shortcuts come from
`powershell -ExecutionPolicy Bypass -File scripts\create_shortcut.ps1`; re-run it after
moving the repo, or add `-Hotkey "CTRL+ALT+L"` to pick a different key.

**Claude Code in VS Code directly** works too. Open this folder and ask, for example,
"run my daily briefing". [.claude/CLAUDE.md](.claude/CLAUDE.md) tells the session to act
as the orchestrator, and the hook enforces it.

**First run:** open the project in Claude Code interactively once. Accept the
workspace-trust prompt and approve the project's MCP servers (`/mcp`). Until then,
Claude Code won't start them.

**Optional LangGraph runtime** (needs `ANTHROPIC_API_KEY` with API credits):

```bash
uv run lifeassist chat                     # talk to the orchestrator
uv run lifeassist daily                    # security check → inbox triage → to-do → time blocks → briefing
uv run lifeassist weekly                   # weekly planning session
uv run lifeassist security                 # 7-day security sweep
uv run lifeassist daily --unattended       # scheduled run: every approval is auto-declined
uv run langgraph dev                       # LangGraph Studio (graph: life_assistant)
uv run pytest                              # offline tests (no network, no LLM)
```

After editing a spec, `policy.yaml`, or `mcp_servers.json`, run
`uv run lifeassist sync-agents` to regenerate `.claude/agents/` and `.mcp.json`.

## Privacy notes

- `data/` holds to-do lists, schedules, reports, memory, logs, and the workbook. Git
  ignores it, but **this repo is inside OneDrive, so OneDrive syncs `data/` to the
  cloud.** To keep it on this machine only, set `LIFEASSIST_DATA_DIR` in `.env` to a
  folder outside OneDrive.
- LangSmith traces include prompts and tool output, such as email subjects. Set
  `LANGSMITH_HIDE_INPUTS` and `LANGSMITH_HIDE_OUTPUTS` to `true` to send only timings and
  structure.
- Context7 and the LangChain docs server are external services. The security officer is
  instructed to send them only library and error questions, never personal data.
