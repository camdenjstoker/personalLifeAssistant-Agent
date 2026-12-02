"""lib/lifeassist/session.py + the launcher window — no LLM, no network, no real launches."""
import asyncio
import json
from types import SimpleNamespace
from urllib.parse import unquote

import pytest
from langchain_core.messages import AIMessage
from lifeassist.session import QUICK_ACTIONS, run_turn, status_lines


class FakeApp:
    """First call pauses for approval of a send; the resume reports what the owner chose."""

    def __init__(self):
        self.calls = []

    async def ainvoke(self, inp, config):
        self.calls.append(inp)
        if len(self.calls) == 1:
            req = {"agent": "email_manager", "tool": "gmail_send_message"}
            return {"__interrupt__": [SimpleNamespace(id="i1", value=req)], "messages": []}
        return {"messages": [AIMessage(content="sent" if inp.resume["approved"] else "skipped")]}


def test_run_turn_sync_ask():
    assert asyncio.run(run_turn(FakeApp(), "hi", "t1", tag="chat",
                                ask=lambda req: {"approved": True})) == "sent"


def test_run_turn_async_ask_decline():
    async def ask(req):
        return {"approved": False, "note": "not now"}
    assert asyncio.run(run_turn(FakeApp(), "hi", "t1", tag="chat", ask=ask)) == "skipped"


def test_status_lines_print_no_secrets(monkeypatch):
    monkeypatch.setenv("CONTEXT7_API_KEY", "ctx7sk-very-secret")
    text = "\n".join(status_lines()[0])
    assert "== MCP servers" in text and "CONTEXT7_API_KEY       set" in text
    assert "ctx7sk-very-secret" not in text


@pytest.fixture
def tk_root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def launcher(tk_root, monkeypatch):
    from lifeassist import claude_code, gui
    monkeypatch.setattr(claude_code.shutil, "which", lambda c: f"C:/bin/{c}.exe")
    monkeypatch.setattr(gui.shutil, "which", lambda c: f"C:/bin/{c}.exe")
    monkeypatch.setattr(gui, "_dotenv_keys", lambda: {"GOOGLE_OAUTH_CLIENT_SECRET", "CANVAS_API_TOKEN"})
    launched, opened = [], []
    app = gui.LauncherApp(tk_root, popen=lambda cmd, **kw: launched.append((cmd, kw)),
                          open_uri=opened.append)
    return app, launched, opened


def test_terminal_launch_runs_orchestrator_without_env_secrets(launcher, monkeypatch):
    app, launched, _ = launcher
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "shh")   # as if load_env() ran
    monkeypatch.setenv("CANVAS_API_TOKEN", "10706~x")
    app.launch(QUICK_ACTIONS["daily"], "Daily briefing")
    cmd, kw = launched[-1]
    assert cmd[:3] == ["C:/bin/claude.exe", "--agent", "orchestrator"]
    assert cmd[-1] == QUICK_ACTIONS["daily"]
    assert "GOOGLE_OAUTH_CLIENT_SECRET" not in kw["env"] and "CANVAS_API_TOKEN" not in kw["env"]
    assert "PATH" in {k.upper() for k in kw["env"]}
    assert app.sessions.item(app.sessions.get_children()[0])["values"][1:] == ["Daily briefing", "Terminal"]


def test_vscode_launch_opens_project_then_claude_tab(launcher, tk_root):
    app, launched, opened = launcher
    app.target.set("vscode")
    app.entry.insert("1.0", "What bills are due this week?")
    app.ask_team()
    assert launched[-1][0][0] == "C:/bin/code.exe"
    app.root.after(2600, app.root.quit)   # the tab opens 2.5 s after VS Code is focused
    app.root.mainloop()
    assert opened and opened[-1].startswith("vscode://anthropic.claude-code/open?prompt=")
    assert "What bills are due this week?" in unquote(opened[-1])
    assert app.entry.get("1.0", "end").strip() == ""


def test_today_and_activity_tabs(launcher, isolated_data):
    app, _, _ = launcher
    from lifeassist.gui import _today
    todo = isolated_data / "todo" / f"{_today()}.md"
    todo.parent.mkdir(parents=True)
    todo.write_text("# To-do\n- Pay electric bill", encoding="utf-8")
    app.refresh_today()
    assert "Pay electric bill" in app.today_text.get("1.0", "end")

    todo.unlink()                                   # only yesterday's plan exists
    (isolated_data / "todo" / "2000-01-01.md").write_text("# To-do\n- Old item", encoding="utf-8")
    app.refresh_today()
    text = app.today_text.get("1.0", "end")
    assert "Most recent: 2000-01-01" in text and "Old item" in text

    log = isolated_data / "logs" / "audit.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"ts": "2026-11-30T15:00:00+00:00", "agent": "email_manager",
                               "event": "violation", "tool": "gcal_create_event"}) + "\n")
    app._tail_activity()
    row = app.activity.item(app.activity.get_children()[-1])["values"]
    assert row[1:] == ["email_manager", "DENIED", "gcal_create_event"]
