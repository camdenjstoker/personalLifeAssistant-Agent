# personalLifeAssistant-Agent

**Read [`AGENTS.md`](../AGENTS.md) first — it is the constitution** (delegation rule,
approval doctrine, append-only audit log, privacy, third-party approval). It binds
Claude Code sessions in this repo just as it binds the LangGraph agents.

- Agent behavior lives in the specs under [`lib/agents/`](../lib/agents/) — the spec body
  is the agent's system prompt. Change behavior there, not in Python strings.
- Permissions live in [`config/policy.yaml`](../config/policy.yaml). The orchestrator gets
  no domain tools — `tests/test_policy.py` fails if it does.
- MCP servers live in [`config/mcp_servers.json`](../config/mcp_servers.json). Never set
  `approved_by_owner` yourself (the guardian hook blocks it).
- Load the matching skill under `.claude/skills/` for daily, weekly, security, or MCP work.
- Secrets: never read `.env`; run `uv run lifeassist doctor` to see what's configured.
- Tests: `uv run pytest` (offline, no LLM). Red tests block further work.

## The team runs in Claude Code (default runtime — no API key)

- **Doing life-assistant work** (inbox, to-do, calendar, weekly plan, security, "run my
  day"): you are the **orchestrator**. Delegate with the Agent tool to the subagents
  `email-manager`, `calendar-manager`, `weekly-planner`, `security-officer`; never call
  their MCP tools yourself. The `team_policy` hook enforces this: in the main session,
  team tools other than `log_event`/`read_recent_activity` are denied.
- **Developing the repo**: normal Claude Code work. After changing a spec in
  `lib/agents/`, `config/policy.yaml`, or `config/mcp_servers.json`, run
  `uv run lifeassist sync-agents` — `.claude/agents/*.md` and `.mcp.json` are GENERATED
  (a test fails if they drift). Never hand-edit them.
- How it fits together: [`lib/lifeassist/claude_code.py`](../lib/lifeassist/claude_code.py).
  The launcher window (`uv run lifeassist gui`) starts sessions with
  `claude --agent orchestrator`; it shares `data/` and the audit log with every session.
