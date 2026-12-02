"""Paths and environment — the single place that knows where things live.

Mirrors canvas-toolbox's `_env_loader`: one helper, called once, so a future change
(another config source, a different data dir) lands in ONE place.

Resolution: real environment variables win over `.env` (python-dotenv override=False).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_env() -> Path | None:
    """Load the repo's .env (if any) without overriding real env vars.
    LIFEASSIST_NO_DOTENV=1 skips it (tests set this so they never see real secrets)."""
    if os.environ.get("LIFEASSIST_NO_DOTENV") == "1":
        return None
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return None
    env_path = REPO_ROOT / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)
        return env_path
    return None


def refresh_windows_path() -> None:
    """Re-read PATH from the registry (Machine + User) so tools installed after this process
    started (e.g. Node.js while VS Code was open) are found. Existing entries are kept."""
    if sys.platform != "win32":
        return
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return
    saved = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as k:
                saved.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            continue
    current = os.environ.get("PATH", "").split(os.pathsep)
    known = {p.lower().rstrip("\\") for p in current if p}
    extra = [p for p in os.pathsep.join(saved).split(os.pathsep)
             if p and p.lower().rstrip("\\") not in known]
    if extra:
        os.environ["PATH"] = os.pathsep.join([*current, *extra])


def force_utf8_console() -> None:
    """Avoid UnicodeEncodeError on Windows cp1252 consoles."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def specs(self) -> Path:
        return self.root / "lib" / "agents"

    @property
    def data(self) -> Path:
        return Path(os.environ.get("LIFEASSIST_DATA_DIR", self.root / "data"))

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    @property
    def audit_log(self) -> Path:
        return self.logs / "audit.jsonl"

    @property
    def activity_log(self) -> Path:
        return self.logs / "activity.md"

    @property
    def alerts(self) -> Path:
        return self.logs / "alerts.jsonl"

    @property
    def todo(self) -> Path:
        return self.data / "todo"

    @property
    def schedules(self) -> Path:
        return self.data / "schedules"

    @property
    def reports(self) -> Path:
        return self.data / "reports"

    @property
    def secrets(self) -> Path:
        """Sign-in token caches for MCP servers. Outside the repo and OneDrive; the
        guardian hook blocks reading anything under ~/.config/lifeassist/."""
        return Path(os.environ.get("LIFEASSIST_SECRETS_DIR", Path.home() / ".config" / "lifeassist"))

    @property
    def workbook(self) -> Path:
        override = os.environ.get("PLANNER_WORKBOOK")
        return Path(override) if override else self.data / "family_planner.xlsx"


def paths() -> Paths:
    return Paths(Path(os.environ.get("LIFEASSIST_ROOT", REPO_ROOT)))


def model_for(agent: str) -> str:
    """Model id for an agent: LLM_MODEL_<AGENT> overrides LLM_MODEL."""
    return os.environ.get(
        f"LLM_MODEL_{agent.upper()}",
        os.environ.get("LLM_MODEL", "anthropic:claude-sonnet-5-5"),
    )


def timezone_name() -> str:
    return os.environ.get("LIFEASSIST_TZ", "America/Boise")
