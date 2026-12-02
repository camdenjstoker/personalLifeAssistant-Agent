"""Audit-log integrity (Rule 3) and the guard's allow / deny / approve paths (Rule 2)."""
import json

import pytest
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.types import Command
from lifeassist.audit_log import AuditLog
from lifeassist.guard import guard_tool
from lifeassist.policy import Policy


def test_chain_verifies_and_detects_tampering(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for i in range(5):
        log.record(agent="email_manager", event="tool_call", tool=f"t{i}", args={"i": i})
    assert log.verify_chain()[0]

    lines = log.path.read_text(encoding="utf-8").splitlines()
    edited = json.loads(lines[2])
    edited["tool"] = "something_else"
    log.path.write_text("\n".join(lines[:2] + [json.dumps(edited)] + lines[3:]) + "\n", encoding="utf-8")
    ok, msg = log.verify_chain()
    assert not ok and "line 3" in msg

    log.path.write_text("\n".join(lines[:2] + lines[3:]) + "\n", encoding="utf-8")  # deletion
    ok, msg = log.verify_chain()
    assert not ok and "chain broken" in msg


def test_bodies_are_redacted_and_long_values_truncated(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    e = log.record(agent="a", event="tool_call", args={"body": "secret email text", "q": "x" * 500})
    assert e["args"]["body"] == "<redacted 17 chars>"
    assert len(e["args"]["q"]) < 200


@tool
def gmail_send_message(to: str, subject: str) -> str:
    """Send an email."""
    return f"sent to {to}"


@tool
def gmail_search_messages(query: str) -> str:
    """Search mail."""
    return "3 results"


@pytest.fixture
def policy():
    return Policy(deny_always=["*forward*"], require_approval=["*send*"],
                  agents={"email_manager": ["gmail_*"], "weekly_planner": ["workbook_*"]})


def test_allow_runs_and_logs(tmp_path, policy):
    log = AuditLog(tmp_path / "a.jsonl")
    t = guard_tool(gmail_search_messages, agent="email_manager", policy=policy, log=log)
    assert t.invoke({"query": "is:unread"}) == "3 results"
    assert log.read()[-1]["event"] == "tool_call"


def test_deny_refuses_and_logs_violation(tmp_path, policy):
    log = AuditLog(tmp_path / "a.jsonl")
    t = guard_tool(gmail_search_messages, agent="weekly_planner", policy=policy, log=log)
    assert t.invoke({"query": "x"}).startswith("DENIED by policy")
    assert log.read()[-1]["event"] == "violation"


def _graph_calling(tool_obj):
    def node(state):
        return {"messages": [("ai", tool_obj.invoke({"to": "a@b.c", "subject": "hi"}))]}
    g = StateGraph(MessagesState)
    g.add_node("n", node)
    g.add_edge(START, "n")
    return g.compile(checkpointer=InMemorySaver())


@pytest.mark.parametrize("answer,expect_sent,event", [
    ({"approved": True}, True, "approved"),
    ({"approved": False, "note": "not now"}, False, "declined"),
])
def test_approval_interrupt_pauses_then_resumes(tmp_path, policy, answer, expect_sent, event):
    log = AuditLog(tmp_path / "a.jsonl")
    send = guard_tool(gmail_send_message, agent="email_manager", policy=policy, log=log)
    app = _graph_calling(send)
    cfg = {"configurable": {"thread_id": "t"}}

    first = app.invoke({"messages": [("user", "go")]}, cfg)
    req = first["__interrupt__"][0].value
    assert req["type"] == "approval_request" and req["tool"] == "gmail_send_message"
    assert log.read() == []  # nothing logged or sent while paused

    final = app.invoke(Command(resume=answer), cfg)
    text = final["messages"][-1].content
    assert ("sent to a@b.c" in text) is expect_sent
    events = [e["event"] for e in log.read()]
    assert events[0] == event
    if expect_sent:
        assert events == ["approved", "tool_call"]
    else:
        assert "not now" in text
    assert log.verify_chain()[0]
