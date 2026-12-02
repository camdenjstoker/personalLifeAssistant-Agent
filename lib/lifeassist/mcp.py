"""Load MCP tools from config/mcp_servers.json — approved servers only (AGENTS.md Rule 5)."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from .audit_log import AuditLog
from .settings import paths

_VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")


@dataclass
class ServerStatus:
    name: str
    enabled: bool
    approved: bool
    missing_env: list[str] = field(default_factory=list)
    missing_command: str | None = None
    loaded_tools: int = 0
    error: str | None = None

    @property
    def active(self) -> bool:
        return (self.enabled and self.approved and not self.missing_env
                and not self.missing_command)

    @property
    def state(self) -> str:
        if not self.enabled:
            return "disabled"
        if not self.approved:
            return "needs owner approval"
        if self.missing_env:
            return f"missing env: {', '.join(self.missing_env)}"
        if self.missing_command:
            return f"'{self.missing_command}' not installed"
        return "active"


def _builtin_vars() -> dict[str, str]:
    """Values ${...} may use without being in .env. Real env vars still win."""
    p = paths()
    return {"LIFEASSIST_DATA_DIR": str(p.data), "LIFEASSIST_ROOT": str(p.root),
            "LIFEASSIST_SECRETS_DIR": str(p.secrets)}


def _expand(value: Any, missing: list[str]) -> Any:
    if isinstance(value, str):
        builtins = _builtin_vars()

        def sub(m: re.Match[str]) -> str:
            v = os.environ.get(m.group(1)) or builtins.get(m.group(1))
            if not v:
                missing.append(m.group(1))
                return ""
            return v
        return _VAR.sub(sub, value)
    if isinstance(value, list):
        return [_expand(v, missing) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v, missing) for k, v in value.items()}
    return value


def read_config(path: Path, *, create_dirs: bool = True
                ) -> tuple[dict[str, dict[str, Any]], list[ServerStatus]]:
    """Return (connections for active servers, status for every server). Never returns secrets
    in the status objects — only names of missing env vars."""
    raw = json.loads(path.read_text(encoding="utf-8")).get("servers", {})
    connections, statuses = {}, []
    for name, cfg in raw.items():
        missing: list[str] = []
        conn = _expand(cfg.get("connection", {}), missing)
        dirs = _expand(cfg.get("ensure_dirs", []), missing)
        st = ServerStatus(name, bool(cfg.get("enabled")), bool(cfg.get("approved_by_owner")),
                          sorted(set(missing)))
        if conn.get("transport") == "stdio" and not shutil.which(conn.get("command", "")):
            st.missing_command = conn.get("command") or "<none>"
        statuses.append(st)
        if st.active:
            if create_dirs:
                for d in dirs:
                    Path(d).mkdir(parents=True, exist_ok=True)
            if conn.get("transport") == "stdio":  # stdio servers need PATH etc. alongside their own vars
                conn["env"] = {**os.environ, **conn.get("env", {})}
            connections[name] = conn
    return connections, statuses


async def load_mcp_tools(path: Path, log: AuditLog) -> tuple[list[BaseTool], list[ServerStatus]]:
    connections, statuses = read_config(path)
    if not connections:
        return [], statuses
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(connections, tool_name_prefix=True)
    tools: list[BaseTool] = []
    for st in statuses:
        if st.name not in connections:
            continue
        try:
            server_tools = await client.get_tools(server_name=st.name)
            st.loaded_tools = len(server_tools)
            tools.extend(server_tools)
        except Exception as exc:  # noqa: BLE001 — one bad server must not sink the team
            st.error = f"{type(exc).__name__}: {exc}"
            log.record(agent="system", event="error", tool=f"mcp:{st.name}", detail=st.error)
    return tools, statuses
