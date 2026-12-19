"""Inject cached CLI agent usage without delaying the calling turn."""

from datetime import datetime, timezone
import json
import math
import os
import subprocess
import threading
import time

_CLI = "/home/shi/.hermes/sandbox-tools/.local/bin/cliw"
_TTL = 300
_lock = threading.Lock()
_entries = None
_updated_at = None
_refreshing = False


def _now():
    return datetime.now(timezone.utc)


def _parse_resets_at(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_usage(data):
    entries = []
    for agent in data["agents"]:
        name = agent.get("agent")
        window = agent.get("windows", {}).get("5h") or {}
        used = window.get("used_percent")
        if not isinstance(name, str) or not name or isinstance(used, bool):
            continue
        if not isinstance(used, (int, float)) or not math.isfinite(used):
            continue
        entries.append((name, used, _parse_resets_at(window.get("resets_at"))))
    return entries or None


def _format_reset(resets_at, now):
    if resets_at is None:
        return ""
    seconds = (resets_at - now).total_seconds()
    if seconds <= 0:
        return ""
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        left = f"{hours}h{minutes:02d}m" if minutes else f"{hours}h"
    else:
        left = f"{minutes}m"
    return f" (reset {left})"


def _format_usage(entries, now=None):
    if not entries:
        return None
    if now is None:
        now = _now()
    parts = []
    for name, used, resets_at in entries:
        warning = "⚠" if used >= 80 else ""
        parts.append(f"{name} {used:.0f}%{warning}{_format_reset(resets_at, now)}")
    return "[agent usage 5h] " + " · ".join(parts)


def _refresh():
    global _entries, _updated_at, _refreshing
    entries = None
    try:
        result = subprocess.run(
            [os.environ.get("AGENT_USAGE_CLIW", _CLI), "usage", "--window", "5h", "--json"],
            capture_output=True, text=True, check=True, timeout=30,
        )
        entries = _parse_usage(json.loads(result.stdout))
    except Exception:
        pass
    finally:
        with _lock:
            _entries = entries
            _updated_at = time.monotonic()
            _refreshing = False


def _cached_line(now=None):
    global _refreshing
    try:
        with _lock:
            entries = _entries
            if not _refreshing and (_updated_at is None or time.monotonic() - _updated_at >= _TTL):
                _refreshing = True
                try:
                    threading.Thread(target=_refresh, daemon=True).start()
                except Exception:
                    _refreshing = False
                    return None
            return _format_usage(entries, now)
    except Exception:
        return None


def pre_llm_call(session_id="", platform="", **kwargs):
    try:
        if platform in ("cron", "subagent") or kwargs.get("parent_session_id"):
            return None
        return _cached_line()
    except Exception:
        return None


def register(ctx):
    ctx.register_hook("pre_llm_call", pre_llm_call)
    _cached_line()
