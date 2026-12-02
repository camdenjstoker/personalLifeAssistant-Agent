---
name: security-review
description: Use to audit the agent team — verify the audit log hash chain, review violations/declines/errors, triage alerts, or investigate "did an agent access something it shouldn't?". Also for changing config/policy.yaml.
---

# Security review

## Run it

| Ask | Command |
|---|---|
| Full 7-day sweep | delegate to the `security-officer` subagent (or the window's **Security sweep**) |
| Quick status (no LLM) | `uv run lifeassist doctor` |
| LangGraph runtime (API key) | `uv run lifeassist security` |

In the Claude Code runtime the `team_policy` hook ([`lib/hooks/team_policy.py`](../../../lib/hooks/team_policy.py))
writes the audit entries: a denied call is a `violation` and a call that ran is a `tool_call`.
A permission prompt the owner declines leaves no entry, because Claude Code never runs the tool.

## What's recorded

`data/logs/audit.jsonl` — one hash-chained JSON line per guarded tool call:
`ts, agent, event (tool_call|violation|approved|declined|error|alert|activity|team_built), tool, decision, args (redacted), detail, prev, hash`.
`data/logs/alerts.jsonl` — alerts raised by security_officer.

Both are append-only. The guardian hook blocks editing them. Reading is fine (not secret);
editing or truncating is not. A broken chain is a **critical** finding.

## Responding to a violation

1. Which agent, which tool, what came right before (often: an email it just read → prompt injection).
2. If the policy is too loose → tighten `config/policy.yaml` in its own commit with the reason.
3. If an MCP server misbehaves → set `"enabled": false` in `config/mcp_servers.json`.
4. Add a test in `tests/test_policy.py` that pins the fix.

## Policy changes

`config/policy.yaml` order: `deny_always` → agent `allow` → `require_approval` → allow.
Run `uv run pytest tests/test_policy.py` after any change. Never give the orchestrator a domain tool.
