#!/usr/bin/env python3
"""Claude Code PreToolUse / PostToolUse hook for the agent team's MCP tools.

Applies config/policy.yaml to every `mcp__<server>__<tool>` call made by the main session
(= orchestrator) or a team subagent, and writes the audit log. Logic lives in
lib/lifeassist/claude_code.py (pre_tool_use / post_tool_use) so it is unit-tested.

Usage (from .claude/settings.json):  team_policy.py pre | post
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lifeassist.claude_code import hook_main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(hook_main(sys.argv[1] if len(sys.argv) > 1 else "pre"))
