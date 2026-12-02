"""Claude Code runtime: the policy hook, generated subagents/.mcp.json, and MCP launchers."""
import asyncio
import json

import pytest
from lifeassist import claude_code as cc
from lifeassist.audit_log import AuditLog
from lifeassist.settings import paths
from lifeassist.tools import local_tools


@pytest.mark.parametrize("claude,policy", [
    ("mcp__gmail__search_messages", "gmail_search_messages"),
    ("mcp__school_outlook__send-mail", "school_outlook_send-mail"),
    ("mcp__langchain_docs__search", "langchain_docs_search"),
    ("mcp__lifeassist__save_daily_todo", "save_daily_todo"),
    ("mcp__claude_ai_Context7__query-docs", None),   # owner's own connector, not the team's
    ("Bash", None),
    ("mcp__gmail", None),
])
def test_tool_name_mapping(claude, policy):
    assert cc.policy_tool_name(claude) == policy


def _pre(tool, agent_type=None, **inp):
    event = {"tool_name": tool, "tool_input": inp}
    if agent_type:
        event["agent_type"] = agent_type
    out = cc.pre_tool_use(event)
    return out and out["hookSpecificOutput"]["permissionDecision"]


def test_main_session_is_the_orchestrator_and_cannot_do_domain_work():
    """Rule 1 in Claude Code: no agent_type = main session = orchestrator."""
    assert _pre("mcp__gmail__search_messages") == "deny"
    assert _pre("mcp__lifeassist__save_daily_todo") == "deny"
    assert _pre("mcp__lifeassist__log_event", summary="x") == "allow"
    assert _pre("mcp__gmail__search_messages", agent_type="orchestrator") == "deny"


@pytest.mark.parametrize("tool,agent,expected", [
    ("mcp__gmail__search_messages", "email-manager", "allow"),
    ("mcp__gmail__send_message", "email-manager", "ask"),            # Rule 2 → permission prompt
    ("mcp__school_outlook__create-calendar-event", "email-manager", "deny"),  # fine-grained policy
    ("mcp__school_outlook__create-calendar-event", "calendar-manager", "deny"),  # read-only calendar
    ("mcp__gcal__create_event", "calendar-manager", "ask"),        # personal calendar, approved
    ("mcp__lifeassist__canvas_upcoming", "email-manager", "allow"),
    ("mcp__lifeassist__workbook_write_rows", "weekly-planner", "ask"),
    ("mcp__files__write_file", "security-officer", "deny"),
    ("mcp__gmail__search_messages", "Explore", "deny"),              # non-team subagents
    ("mcp__gmail__forward_message", "email-manager", "deny"),        # deny_always
])
def test_subagent_decisions(tool, agent, expected):
    assert _pre(tool, agent_type=agent) == expected


def test_hook_applies_the_archive_rule_and_audits_it():
    archive = {"message_id": "m1", "remove_label_ids": ["INBOX"]}
    assert _pre("mcp__gmail__modify_gmail_message_labels", "email-manager", **archive) == "allow"
    assert _pre("mcp__gmail__modify_gmail_message_labels", "email-manager",
                message_id="m1", add_label_ids=["TRASH"]) == "ask"
    cc.post_tool_use({"tool_name": "mcp__gmail__modify_gmail_message_labels", "agent_type": "email-manager",
                      "tool_input": archive, "tool_response": "ok"})
    assert AuditLog(paths().audit_log).read()[-1]["decision"] == "auto_allowed"


@pytest.mark.parametrize("args,expected", [
    ({"path": "@/reports/week-of-2026-11-30.md"}, "allow"),       # @ = the data folder
    ({"path": "@/todo"}, "allow"),
    ({"paths": ["@/todo/a.md", "@/schedules/b.md"]}, "allow"),
    ({"path": ".env"}, "deny"),                                   # the secret file (repo root)
    ({"path": "@/logs/audit.jsonl"}, "deny"),                     # audit trail
    ({"path": "@/memory/household.jsonl"}, "deny"),
    ({"path": "@/reports/../../.env"}, "deny"),                   # traversal
    ({"paths": ["@/todo/a.md", "config/policy.yaml"]}, "deny"),
    ({"source": "@/todo/a.md", "destination": "lib/x.md"}, "deny"),
    ({"path": "C:/Users"}, "deny"),
    ({}, "allow"),                                                # list_allowed_directories
])
def test_files_tools_are_confined_to_the_data_sandbox(args, expected):
    """Backstop for the filesystem server: Claude Code's Roots can widen what the server
    itself allows, so the hook rejects any path outside data/{documents,reports,todo,schedules}."""
    data = str(paths().data)

    def sub(v):
        return [sub(x) for x in v] if isinstance(v, list) else v.replace("@", data, 1)
    args = {k: sub(v) for k, v in args.items()}
    assert _pre("mcp__files__read_text_file", agent_type="weekly-planner", **args) == expected


def test_files_server_confines_client_roots():
    raw = json.loads((paths().config / "mcp_servers.json").read_text(encoding="utf-8"))
    assert "--confine-roots" in raw["servers"]["files"]["connection"]["args"]


def test_unrelated_tools_get_no_opinion():
    assert cc.pre_tool_use({"tool_name": "Read", "tool_input": {}}) is None
    assert cc.pre_tool_use({"tool_name": "mcp__claude_ai_Gmail__search", "tool_input": {}}) is None


def test_violations_and_calls_are_audited():
    _pre("mcp__gmail__search_messages")  # orchestrator → violation
    cc.post_tool_use({"tool_name": "mcp__gmail__send_message", "agent_type": "email-manager",
                      "tool_input": {"to": "a@b.c", "body": "secret text"}, "tool_response": "ok"})
    log = AuditLog(paths().audit_log)
    entries = log.read()
    assert [e["event"] for e in entries] == ["violation", "tool_call"]
    assert entries[0]["agent"] == "orchestrator"
    assert entries[1]["decision"] == "approved"
    assert "secret text" not in json.dumps(entries)   # bodies redacted
    assert log.verify_chain()[0]


def test_hook_fails_toward_asking(monkeypatch, capsys):
    monkeypatch.setattr(cc, "pre_tool_use", lambda e: 1 / 0)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(
        json.dumps({"tool_name": "mcp__gmail__send_message"})))
    cc.hook_main("pre")
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_generated_claude_code_files_are_in_sync():
    """Run `uv run lifeassist sync-agents` if this fails."""
    for path, content in cc.generated_files().items():
        assert path.exists(), f"missing {path}"
        assert path.read_text(encoding="utf-8") == content, f"stale {path.name}"


def test_orchestrator_subagent_has_no_domain_tools():
    text = cc.render_agent("orchestrator")
    tools_line = next(line for line in text.splitlines() if line.startswith("tools:"))
    assert tools_line == ('tools: "Agent, mcp__lifeassist__log_event, '
                          'mcp__lifeassist__read_recent_activity"')


def test_subagent_tools_follow_policy():
    assert "mcp__gmail__*" in cc.claude_tools_for("email_manager")
    assert "mcp__gcal__*" not in cc.claude_tools_for("email_manager")
    sec = cc.claude_tools_for("security_officer")
    assert "mcp__lifeassist__raise_alert" in sec and "mcp__lifeassist__workbook_write_rows" not in sec


def test_mcp_json_routes_every_server_through_the_approval_launcher():
    servers = json.loads(cc.render_mcp_json())["mcpServers"]
    raw = json.loads((paths().config / "mcp_servers.json").read_text(encoding="utf-8"))["servers"]
    assert set(servers) == {"lifeassist", *raw}
    for name, entry in servers.items():
        if name == "lifeassist":
            continue
        launcher = " ".join(entry.get("args", [])) + entry.get("headersHelper", "")
        assert f"mcp-run {name}" in launcher or f"mcp-headers {name}" in launcher
        assert "headers" not in entry   # secrets never sit in .mcp.json


def test_unapproved_servers_refuse_to_start(capsys):
    assert cc.mcp_run("gmail") == 1
    assert cc.mcp_headers("langsmith") == 1
    assert "needs owner approval" in capsys.readouterr().err


def test_local_mcp_server_exposes_every_local_tool():
    server = cc.build_local_server()
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {t.name for t in local_tools()}


def test_claude_command_runs_as_orchestrator(monkeypatch):
    monkeypatch.setattr(cc.shutil, "which", lambda c: f"C:/bin/{c}.exe")
    assert cc.claude_command("hi", "Life Assistant") == [
        "C:/bin/claude.exe", "--agent", "orchestrator", "--name", "Life Assistant", "hi"]
