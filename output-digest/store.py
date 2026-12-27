"""Spill-file and usage-JSONL storage for output-digest."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import hermes_runtime


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def spill_dir() -> Path:
    return hermes_runtime.profile_home() / "cache" / "spillover"


def usage_path() -> Path:
    return hermes_runtime.profile_home() / "plugin-data" / "output-digest" / "usage.jsonl"


def _safe_id(tool_call_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(tool_call_id)).strip("._-")
    return safe[:120] or "call"


def save_text(content: str, tool_call_id: str) -> Path | None:
    data = content.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()[:12]
    directory = spill_dir()
    target = directory / f"digest-{_safe_id(tool_call_id)}-{digest}.txt"
    tmp = None
    try:
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".digest-", suffix=".tmp")
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
        tmp = None
        os.chmod(target, 0o600)
        return target
    except OSError:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return None


def append_event(record: dict) -> None:
    try:
        path = usage_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        line = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except Exception:
        pass
