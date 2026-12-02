#!/usr/bin/env python3
"""Claude Code PreToolUse guardrail for this repo (pattern from canvas-toolbox's grade_guardian).

The LangGraph team is guarded by lib/lifeassist/guard.py. THIS hook guards the *other*
agent in the repo — Claude Code itself — so a coding session can't leak secrets or
rewrite the audit trail. Harness-enforced: the model cannot turn it off.

DENIES
  - Read / Bash raw-display (cat, head, tail, less, more, type, Get-Content, python open)
    of secret files: .env*, credentials*.json, client_secret*.json, token*.json, *.pem,
    *.key, ~/.config/lifeassist/*  (Rule 4: secrets never enter LLM context).
    `.env.example` is allowed — it's a template with no values.
  - Write / Edit of data/logs/audit.jsonl and data/logs/alerts.jsonl, and Bash commands
    that redirect into, truncate, or delete them (Rule 3: append-only, tamper-evident).
  - Write / Edit that flips "approved_by_owner": true in config/mcp_servers.json
    (Rule 5: only the owner approves third-party servers — they edit that line by hand).

Fails OPEN on internal errors — a guardrail must never brick the session.
Exit 2 = block; stderr is shown to the agent.
"""
from __future__ import annotations

import json
import re
import sys

SECRET = re.compile(
    r"(^|[\\/\s\"'])(\.env(?!\.example)(\.[\w-]+)?|credentials[\w-]*\.json|client_secret[\w-]*\.json"
    r"|token[\w-]*\.json|[\w-]+\.pem|[\w-]+\.key)(\s|$|[\"'])"
    r"|\.config[\\/]lifeassist[\\/]",
    re.IGNORECASE,
)
DISPLAY = re.compile(r"\b(cat|head|tail|less|more|type|bat|strings|xxd|od|Get-Content|gc|open\()\b",
                     re.IGNORECASE)
AUDIT = re.compile(r"data[\\/]logs[\\/](audit|alerts)\.jsonl", re.IGNORECASE)
# A mutation whose TARGET is the log: the path must follow the verb/redirect directly
# (optionally after flags/quotes). Merely mentioning the path elsewhere in a command —
# e.g. docs written via `cat > SKILL.md <<EOF ... data/logs/audit.jsonl ...` — is fine.
_LOG_PATH = r"[\"']?[^\s\"'<>|;]*data[\\/]logs[\\/](?:audit|alerts)\.jsonl"
AUDIT_MUTATE = re.compile(
    r"(?:>>?\s*"
    r"|\b(?:tee|rm|del|truncate|mv|cp|Remove-Item|Set-Content|Clear-Content|Out-File|Add-Content"
    r"|Move-Item|Copy-Item)\b(?:\s+-{1,2}[\w-]+(?:\s+\d+)?)*\s+"
    r"|\bsed\s+-i\S*\s+(?:'[^']*'|\"[^\"]*\"|\S+)\s+)" + _LOG_PATH,
    re.IGNORECASE,
)
APPROVE_FLIP = re.compile(r"\"approved_by_owner\"\s*:\s*true", re.IGNORECASE)


def deny(msg: str) -> None:
    print(f"BLOCKED by lib/hooks/guardian.py: {msg}", file=sys.stderr)
    sys.exit(2)


def check(call: dict) -> None:
    tool = call.get("tool_name", "")
    inp = call.get("tool_input", {}) or {}
    path = str(inp.get("file_path", "") or inp.get("path", ""))

    if tool == "Read" and SECRET.search(" " + path + " "):
        deny("secret files never enter context (AGENTS.md Rule 4). "
             "Use `uv run lifeassist doctor` to see which keys are set.")

    if tool in ("Write", "Edit", "MultiEdit"):
        if AUDIT.search(path):
            deny("the audit/alert logs are append-only (AGENTS.md Rule 3). "
                 "Only lib/lifeassist/audit_log.py writes them.")
        if path.replace("\\", "/").endswith("config/mcp_servers.json"):
            new = str(inp.get("content", "")) + str(inp.get("new_string", ""))
            old = str(inp.get("old_string", ""))
            if len(APPROVE_FLIP.findall(new)) > len(APPROVE_FLIP.findall(old)) and tool != "Write":
                deny("only the owner sets approved_by_owner (AGENTS.md Rule 5). Ask them to edit it.")
            if tool == "Write" and APPROVE_FLIP.search(new):
                deny("only the owner sets approved_by_owner (AGENTS.md Rule 5). Ask them to edit it.")

    if tool in ("Bash", "PowerShell"):
        cmd = str(inp.get("command", ""))
        if SECRET.search(" " + cmd + " ") and DISPLAY.search(cmd):
            deny("don't display secret files (AGENTS.md Rule 4). "
                 "Use `uv run lifeassist doctor` to check configuration.")
        if AUDIT_MUTATE.search(cmd):
            deny("the audit/alert logs are append-only (AGENTS.md Rule 3).")


def main() -> None:
    try:
        call = json.loads(sys.stdin.read() or "{}")
    except Exception:  # noqa: BLE001
        sys.exit(0)
    try:
        check(call)
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 — fail open
        sys.exit(0)
    sys.exit(0)


if __name__ == "__main__":
    main()
