"""config/mcp_servers.json + lib/lifeassist/mcp.py — AGENTS.md Rule 5 and the requested server set."""
import json

import pytest
from lifeassist import mcp
from lifeassist.mcp import read_config
from lifeassist.settings import paths

CONFIG = paths().config / "mcp_servers.json"
REQUIRED = {"gmail", "gcal", "school_outlook", "work_outlook", "work_google", "memory", "files",
            "langsmith", "langchain_docs", "context7"}


@pytest.fixture
def servers():
    return json.loads(CONFIG.read_text(encoding="utf-8"))["servers"]


def test_requested_servers_are_configured(servers):
    assert REQUIRED <= set(servers)


def test_every_server_names_its_source_and_users(servers):
    for name, cfg in servers.items():
        assert cfg.get("source"), name
        assert cfg.get("used_by"), name
        assert "approved_by_owner" in cfg, name


def test_unapproved_servers_never_load(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp.shutil, "which", lambda cmd: f"/bin/{cmd}")
    cfg = {"servers": {"x": {"enabled": True, "approved_by_owner": False,
                             "connection": {"transport": "stdio", "command": "npx", "args": []}}}}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(cfg))
    connections, statuses = read_config(path)
    assert connections == {}
    assert statuses[0].state == "needs owner approval"


def test_builtin_vars_and_ensure_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFEASSIST_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(mcp.shutil, "which", lambda cmd: f"/bin/{cmd}")
    cfg = {"servers": {"memory": {
        "enabled": True, "approved_by_owner": True,
        "ensure_dirs": ["${LIFEASSIST_DATA_DIR}/memory"],
        "connection": {"transport": "stdio", "command": "npx", "args": [],
                       "env": {"MEMORY_FILE_PATH": "${LIFEASSIST_DATA_DIR}/memory/h.jsonl"}}}}}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(cfg))
    connections, statuses = read_config(path)
    assert statuses[0].active
    assert (tmp_path / "data" / "memory").is_dir()
    assert connections["memory"]["env"]["MEMORY_FILE_PATH"].endswith("h.jsonl")
    assert "PATH" in {k.upper() for k in connections["memory"]["env"]}


def test_missing_launcher_and_env_are_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp.shutil, "which", lambda cmd: None)
    monkeypatch.delenv("NOPE_KEY", raising=False)
    cfg = {"servers": {
        "a": {"enabled": True, "approved_by_owner": True,
              "connection": {"transport": "stdio", "command": "npx", "args": []}},
        "b": {"enabled": True, "approved_by_owner": True,
              "connection": {"transport": "streamable_http", "url": "https://x",
                             "headers": {"Authorization": "Bearer ${NOPE_KEY}"}}}}}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(cfg))
    connections, statuses = read_config(path)
    assert connections == {}
    by_name = {s.name: s for s in statuses}
    assert by_name["a"].state == "'npx' not installed"
    assert by_name["b"].state == "missing env: NOPE_KEY"


def test_accounts_are_pinned_and_isolated(servers):
    """Each Microsoft account gets its own pinned username and token cache, kept outside
    the repo; the personal Google account is the one shared by gmail + gcal."""
    school, work = servers["school_outlook"]["connection"]["env"], servers["work_outlook"]["connection"]["env"]
    assert school["MS365_MCP_EXPECTED_USERNAME"] == "${SCHOOL_MICROSOFT_EMAIL}"
    assert work["MS365_MCP_EXPECTED_USERNAME"] == "${WORK_MICROSOFT_EMAIL}"
    assert school["MS365_MCP_TOKEN_CACHE_PATH"] != work["MS365_MCP_TOKEN_CACHE_PATH"]
    assert all(v.startswith("${LIFEASSIST_SECRETS_DIR}") for k, v in school.items() if k.endswith("_PATH"))
    for name in ("gmail", "gcal"):
        assert servers[name]["connection"]["env"]["USER_GOOGLE_EMAIL"] == "${USER_GOOGLE_EMAIL}"
    assert servers["work_google"]["connection"]["env"]["USER_GOOGLE_EMAIL"] == "${WORK_GOOGLE_EMAIL}"


def test_filesystem_server_cannot_reach_logs_or_memory(servers):
    roots = " ".join(servers["files"]["connection"]["args"])
    assert "/logs" not in roots and "/memory" not in roots
    assert "LIFEASSIST_DATA_DIR}/" in roots  # never the repo root or home dir
