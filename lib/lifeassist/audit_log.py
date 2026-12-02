"""Append-only, hash-chained audit log (AGENTS.md Rule 3).

Each line is a JSON object carrying `prev` (the SHA-256 of the previous raw line) and
`hash` (SHA-256 of this entry without its `hash` field). Editing or deleting any line
breaks the chain, which `verify_chain()` reports with the first bad line number.

Privacy (Rule 4): argument values are truncated, and fields that usually carry message
content (body, content, html, text, message) are replaced with their length.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS = "0" * 64
_REDACT_KEYS = {"body", "content", "html", "text", "message", "html_body", "body_preview", "raw"}
_MAX_VALUE = 160
_lock = threading.Lock()


def _redact(value: Any, key: str = "") -> Any:
    if key.lower() in _REDACT_KEYS and isinstance(value, str):
        return f"<redacted {len(value)} chars>"
    if isinstance(value, dict):
        return {k: _redact(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value[:20]]
    if isinstance(value, str) and len(value) > _MAX_VALUE:
        return value[:_MAX_VALUE] + f"…(+{len(value) - _MAX_VALUE})"
    return value


def _digest(entry: dict[str, Any]) -> str:
    canonical = json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@contextlib.contextmanager
def _file_lock(path: Path, timeout: float = 10.0) -> Iterator[None]:
    """Cross-process lock. Claude Code runs one hook process per tool call, often in
    parallel; without this, two writers can read the same `prev` hash and fork the chain."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    fh = open(lock_path, "a+b")  # noqa: SIM115 — closed in finally
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"could not lock {lock_path}") from None
                time.sleep(0.02)
        yield
    finally:
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


def _last_hash(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS
    with path.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        block = min(size, 8192)
        fh.seek(size - block)
        tail = fh.read().decode("utf-8", errors="replace").strip().splitlines()
    try:
        return json.loads(tail[-1])["hash"]
    except (IndexError, KeyError, json.JSONDecodeError):
        return "corrupt"


class AuditLog:
    def __init__(self, path: Path):
        self.path = path

    def record(self, *, agent: str, event: str, tool: str | None = None,
               decision: str | None = None, args: dict[str, Any] | None = None,
               detail: str | None = None) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, _file_lock(self.path):
            entry: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "agent": agent,
                "event": event,
            }
            if tool is not None:
                entry["tool"] = tool
            if decision is not None:
                entry["decision"] = decision
            if args:
                entry["args"] = _redact(args)
            if detail:
                entry["detail"] = _redact(detail)
            entry["prev"] = _last_hash(self.path)
            entry["hash"] = _digest(entry)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            return entry

    def read(self, limit: int | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if limit:
            lines = lines[-limit:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                out.append({"event": "unparseable_line"})
        return out

    def verify_chain(self) -> tuple[bool, str]:
        """Return (ok, message). Message names the first broken line, if any."""
        if not self.path.exists():
            return True, "audit log empty (no entries yet)"
        prev = GENESIS
        count = 0
        for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                return False, f"line {n}: not valid JSON"
            claimed = entry.pop("hash", None)
            if entry.get("prev") != prev:
                return False, f"line {n}: chain broken (prev hash mismatch — a line was removed or reordered)"
            if _digest(entry) != claimed:
                return False, f"line {n}: content altered (hash mismatch)"
            prev = claimed
            count = n
        return True, f"chain intact ({count} entries)"
