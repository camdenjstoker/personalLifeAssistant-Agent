"""The Claude Code PreToolUse hook (lib/hooks/guardian.py)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "lib" / "hooks" / "guardian.py"


def run(tool, **inp):
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                       capture_output=True, text=True)
    return p.returncode


@pytest.mark.parametrize("tool,inp", [
    ("Read", {"file_path": "C:/repo/.env"}),
    ("Read", {"file_path": "/repo/credentials.json"}),
    ("Read", {"file_path": "/home/u/.config/lifeassist/token.json"}),
    ("Bash", {"command": "cat .env"}),
    ("PowerShell", {"command": "Get-Content .env.local"}),
    ("Write", {"file_path": "/repo/data/logs/audit.jsonl", "content": "{}"}),
    ("Edit", {"file_path": "/repo/data/logs/alerts.jsonl", "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "echo {} > data/logs/audit.jsonl"}),
    ("Bash", {"command": "rm -f data/logs/audit.jsonl"}),
    ("Bash", {"command": "sed -i 's/x/y/' data/logs/audit.jsonl"}),
    ("Edit", {"file_path": "/repo/config/mcp_servers.json",
              "old_string": '"approved_by_owner": false', "new_string": '"approved_by_owner": true'}),
])
def test_blocks(tool, inp):
    assert run(tool, **inp) == 2


@pytest.mark.parametrize("tool,inp", [
    ("Read", {"file_path": "/repo/.env.example"}),
    ("Read", {"file_path": "/repo/data/logs/audit.jsonl"}),        # reading the log is fine
    ("Bash", {"command": "uv run lifeassist doctor"}),
    ("Bash", {"command": "cat > SKILL.md <<'EOF'\nsee data/logs/audit.jsonl\nEOF"}),  # mention ≠ mutate
    ("Bash", {"command": "wc -l data/logs/audit.jsonl"}),
    ("Edit", {"file_path": "/repo/config/mcp_servers.json",
              "old_string": '"enabled": false', "new_string": '"enabled": true'}),
    ("Write", {"file_path": "/repo/lib/x.py", "content": "print('hi')"}),
])
def test_allows(tool, inp):
    assert run(tool, **inp) == 0
