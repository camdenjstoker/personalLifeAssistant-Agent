"""Life Assistant launcher window — starts Claude Code sessions for the agent team.

    ┌ Open sessions in: (•) Terminal ( ) VS Code         Open data folder · Open project
    ├ Daily briefing · Weekly planning · Security sweep · Open a chat
    │ Ask the team: [..................................] [Start session]
    │ Sessions started (this window)        │ Today │ Activity │ Status
    └ status bar

Terminal: runs `claude --agent orchestrator "<prompt>"` in a new console window; the prompt
starts immediately, and approval prompts appear right there.
VS Code: opens the project and a Claude Code tab with the prompt filled in (press Enter).

Either way the work runs on your Claude plan (no API key), through the subagents in
.claude/agents/, with config/policy.yaml enforced by the team_policy hook. Everything the
team does lands in data/ and the audit log, which the Today and Activity tabs show live.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from tkinter import messagebox, scrolledtext, ttk
from urllib.parse import quote

from .claude_code import claude_command
from .session import QUICK_ACTIONS, status_lines
from .settings import load_env, paths, refresh_windows_path, timezone_name


def _dotenv_keys() -> set[str]:
    from dotenv import dotenv_values
    return set(dotenv_values(paths().root / ".env"))


def launch_env() -> dict[str, str]:
    """The environment for sessions we start: everything EXCEPT what .env defines, so
    Claude's Bash tool can never print a secret. MCP servers load .env themselves."""
    refresh_windows_path()
    drop = _dotenv_keys()
    return {k: v for k, v in os.environ.items() if k not in drop}

TAIL_MS = 1500
TODAY_MS = 30_000
MAX_ACTIVITY_ROWS = 500
FONT = ("Segoe UI", 10)
MONO = ("Consolas", 9)
LABELS = {"daily": "Daily briefing", "weekly": "Weekly planning", "security": "Security sweep"}
EVENT_LABELS = {"tool_call": "ran", "violation": "DENIED", "approved": "approved",
                "declined": "declined", "error": "error", "team_built": "team started",
                "mcp_start": "server start", "activity": "log"}
VSCODE_PREFIX = ("Act as the life-assistant orchestrator (.claude/agents/orchestrator.md): "
                 "delegate to the team's subagents and don't use their tools yourself.\n\n")


def _today() -> str:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(timezone_name())).date().isoformat()


class LauncherApp:
    def __init__(self, root: tk.Tk, *, popen=subprocess.Popen, open_uri=None):
        self.root = root
        self._popen = popen
        self._open_uri = open_uri or _open_uri
        self._log_offset = 0
        self.target = tk.StringVar(value="terminal")

        root.title("Life Assistant")
        root.geometry("1180x740")
        root.minsize(860, 540)
        line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        ttk.Style(root).configure("Treeview", rowheight=line + 6)
        ttk.Style(root).configure("Big.TButton", padding=(14, 8))

        # Bottom-anchored widgets first so display scaling can't push them off-screen.
        self.status = ttk.Label(root, text="Ready", anchor="w", padding=(10, 2, 10, 6))
        self.status.pack(fill="x", side="bottom")
        self._build_top()
        self._build_body()

        self.refresh_status()
        self.refresh_today()
        self.root.after(200, self._tail_activity)

    # ── layout ──────────────────────────────────────────────────────────
    def _build_top(self) -> None:
        bar = ttk.Frame(self.root, padding=(10, 10, 10, 0))
        bar.pack(fill="x")
        ttk.Label(bar, text="Open sessions in:").pack(side="left")
        ttk.Radiobutton(bar, text="Terminal (starts right away)", value="terminal",
                        variable=self.target).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(bar, text="VS Code (prompt filled in, press Enter)", value="vscode",
                        variable=self.target).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Open project in VS Code", command=self.open_project).pack(side="right")
        ttk.Button(bar, text="Open data folder", command=self.open_data).pack(side="right", padx=(0, 6))

        actions = ttk.Frame(self.root, padding=(10, 10, 10, 0))
        actions.pack(fill="x")
        for key, label in LABELS.items():
            ttk.Button(actions, text=label, style="Big.TButton",
                       command=lambda k=key: self.launch(QUICK_ACTIONS[k], LABELS[k])).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Open a chat", style="Big.TButton",
                   command=lambda: self.launch(None, "Chat")).pack(side="left")

        ask = ttk.Frame(self.root, padding=(10, 10, 10, 0))
        ask.pack(fill="x")
        ttk.Label(ask, text="Ask the team:").pack(anchor="w")
        row = ttk.Frame(ask)
        row.pack(fill="x", pady=(2, 0))
        self.entry = tk.Text(row, height=3, wrap="word", font=FONT, relief="solid", borderwidth=1)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self._on_enter)
        ttk.Button(row, text="Start session", command=self.ask_team).pack(side="left", padx=(6, 0), fill="y")
        ttk.Label(ask, text="Enter to start · Shift+Enter for a new line · e.g. \"What bills are due "
                            "this week?\" or \"Unsubscribe me from the store newsletters\"",
                  foreground="#6b6b6b").pack(anchor="w")

    def _build_body(self) -> None:
        panes = ttk.PanedWindow(self.root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=10, pady=10)

        left = ttk.Frame(panes)
        ttk.Label(left, text="Sessions started from this window").pack(anchor="w")
        self.sessions = ttk.Treeview(left, columns=("time", "what", "where"), show="headings", height=6)
        for col, width in (("time", 70), ("what", 220), ("where", 80)):
            self.sessions.heading(col, text=col.title())
            self.sessions.column(col, width=width, stretch=col == "what")
        self.sessions.pack(fill="both", expand=True, pady=(2, 0))
        panes.add(left, weight=2)

        tabs = ttk.Notebook(panes)
        today = ttk.Frame(tabs)
        ttk.Button(today, text="Refresh", command=self.refresh_today).pack(anchor="e", pady=4)
        self.today_text = scrolledtext.ScrolledText(today, font=FONT, state="disabled", wrap="word", height=8)
        self.today_text.pack(fill="both", expand=True)
        tabs.add(today, text="Today")

        activity = ttk.Frame(tabs)
        cols = ("time", "agent", "event", "tool")
        self.activity = ttk.Treeview(activity, columns=cols, show="headings", height=8)
        for col, width in zip(cols, (70, 120, 90, 230), strict=True):
            self.activity.heading(col, text=col.title())
            self.activity.column(col, width=width, stretch=col == "tool")
        self.activity.tag_configure("bad", foreground="#b3261e")
        self.activity.tag_configure("gate", foreground="#8a5a00")
        scroll = ttk.Scrollbar(activity, orient="vertical", command=self.activity.yview)
        self.activity.configure(yscrollcommand=scroll.set)
        self.activity.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        tabs.add(activity, text="Activity")

        status = ttk.Frame(tabs)
        ttk.Button(status, text="Refresh", command=self.refresh_status).pack(anchor="e", pady=4)
        self.status_text = scrolledtext.ScrolledText(status, font=MONO, state="disabled", wrap="none", height=8)
        self.status_text.pack(fill="both", expand=True)
        tabs.add(status, text="Status")
        panes.add(tabs, weight=3)

    # ── launching ───────────────────────────────────────────────────────
    def _on_enter(self, event: tk.Event) -> str | None:
        if event.state & 0x1:  # Shift held → newline
            return None
        self.ask_team()
        return "break"

    def ask_team(self) -> None:
        text = self.entry.get("1.0", "end").strip()
        if not text:
            return
        if self.launch(text, text.splitlines()[0][:60]):
            self.entry.delete("1.0", "end")

    def launch(self, prompt: str | None, label: str) -> bool:
        where = self.target.get()
        try:
            if where == "vscode":
                self._launch_vscode(prompt)
            else:
                self._launch_terminal(prompt, f"Life Assistant · {label} · {_today()}")
        except FileNotFoundError as exc:
            messagebox.showerror("Couldn't start Claude Code", str(exc), parent=self.root)
            return False
        self.sessions.insert("", 0, values=(datetime.now().strftime("%H:%M"), label,
                                            "VS Code" if where == "vscode" else "Terminal"))
        self.status.configure(text=f"Started: {label}"
                                   + (" — press Enter in the Claude Code tab" if where == "vscode" else ""))
        return True

    def _launch_terminal(self, prompt: str | None, name: str) -> None:
        cmd = claude_command(prompt, name)
        kwargs = {"cwd": str(paths().root), "env": launch_env()}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE  # type: ignore[attr-defined]
        self._popen(cmd, **kwargs)

    def _launch_vscode(self, prompt: str | None) -> None:
        code = shutil.which("code")
        if not code:
            raise FileNotFoundError("The `code` command isn't on PATH. In VS Code run "
                                    "'Shell Command: Install code command in PATH'.")
        self._popen([code, str(paths().root)], env=launch_env())
        uri = "vscode://anthropic.claude-code/open"
        if prompt:
            uri += "?prompt=" + quote(VSCODE_PREFIX + prompt, safe="")
        # Give VS Code a moment to focus the project window before the tab opens in it.
        self.root.after(2500, lambda: self._open_uri(uri))

    def open_project(self) -> None:
        try:
            self._launch_vscode(None)
        except FileNotFoundError as exc:
            messagebox.showinfo("VS Code not found", str(exc), parent=self.root)

    def open_data(self) -> None:
        folder = paths().data
        folder.mkdir(parents=True, exist_ok=True)
        self._open_uri(str(folder))

    # ── live views ──────────────────────────────────────────────────────
    def refresh_today(self) -> None:
        p, day = paths(), _today()
        parts = []
        for title, folder in (("To-do", p.todo), ("Schedule", p.schedules)):
            path = folder / f"{day}.md"
            if path.exists():
                parts.append(path.read_text(encoding="utf-8").strip())
                continue
            # A run late in the evening saves under that day's date; show the newest one,
            # clearly labeled, instead of an empty tab.
            older = sorted(f for f in folder.glob("*.md") if f.stem < day) if folder.exists() else []
            if older:
                parts.append(f"(Most recent: {older[-1].stem}. Run the Daily briefing for today's.)\n\n"
                             + older[-1].read_text(encoding="utf-8").strip())
            else:
                parts.append(f"# {title}\nNothing saved for {day} yet — run the Daily briefing.")
        for sub in ("grades", "school"):
            report_md = p.reports / sub / f"{day}.md"
            if report_md.exists():
                parts.append(report_md.read_text(encoding="utf-8").strip())
        report = sorted(p.reports.glob("week-of-*.md"))[-1:] if p.reports.exists() else []
        if report:
            parts.append(f"Latest weekly report: {report[0].name}")
        self._set_text(self.today_text, "\n\n".join(parts))
        self.root.after(TODAY_MS, self.refresh_today)

    def refresh_status(self) -> None:
        try:
            lines, _ = status_lines()
            text = "\n".join(lines)
        except Exception as exc:  # noqa: BLE001
            text = f"Could not read status: {type(exc).__name__}: {exc}"
        self._set_text(self.status_text, text)

    @staticmethod
    def _set_text(widget: scrolledtext.ScrolledText, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _tail_activity(self) -> None:
        path = paths().audit_log
        try:
            size = path.stat().st_size if path.exists() else 0
            if size < self._log_offset:
                self._log_offset = 0
            if size > self._log_offset:
                with path.open("r", encoding="utf-8") as fh:
                    fh.seek(self._log_offset)
                    chunk = fh.read()
                    self._log_offset = fh.tell()
                for line in chunk.splitlines():
                    self._add_activity(line)
        except OSError:
            pass
        self.root.after(TAIL_MS, self._tail_activity)

    def _add_activity(self, line: str) -> None:
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            return
        try:
            when = datetime.fromisoformat(e.get("ts", "")).astimezone().strftime("%H:%M:%S")
        except ValueError:
            when = ""
        event = e.get("event", "")
        tag = (("bad",) if event in ("violation", "error")
               else ("gate",) if event in ("approved", "declined") or e.get("decision") == "approved" else ())
        self.activity.insert("", "end", values=(when, e.get("agent", ""),
                                                EVENT_LABELS.get(event, event), e.get("tool", "")), tags=tag)
        rows = self.activity.get_children()
        if len(rows) > MAX_ACTIVITY_ROWS:
            self.activity.delete(*rows[: len(rows) - MAX_ACTIVITY_ROWS])
        self.activity.see(self.activity.get_children()[-1])


def _open_uri(target: str) -> None:
    if sys.platform == "win32":
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target])


def _detach_std_streams() -> None:
    """Under pythonw (the windowless launcher) stdout/stderr are None; point them at a log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_dir = paths().logs
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = open(log_dir / "gui-console.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


_MUTEX_NAME = "Local\\LifeAssistantLauncher"
_mutex_handle = None  # held for the life of the process


def _already_running() -> bool:
    """Single instance (Windows): if the launcher is already open, bring it to the front
    and return True, so pressing the hotkey twice never opens a second window."""
    global _mutex_handle
    if sys.platform != "win32":
        return False
    import ctypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    _mutex_handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
    if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    hwnd = u32.FindWindowW(None, "Life Assistant")
    if hwnd:
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE (un-minimize)
        u32.SetForegroundWindow(hwnd)
    return True


def main() -> int:
    if _already_running():
        return 0
    load_env()
    _detach_std_streams()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    LauncherApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
