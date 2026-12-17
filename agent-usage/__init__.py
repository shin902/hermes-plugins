"""Inject cached CLI agent usage without delaying the calling turn."""

import json
import math
import os
import subprocess
import threading
import time

_CLI = "/home/shi/.hermes/sandbox-tools/.local/bin/cliw"
_TTL = 300
_lock = threading.Lock()
_line = None
_updated_at = None
_refreshing = False


def _format_usage(data):
    entries = []
    for agent in data["agents"]:
        name = agent.get("agent")
        window = agent.get("windows", {}).get("5h") or {}
        used = window.get("used_percent")
        if not isinstance(name, str) or not name or isinstance(used, bool):
            continue
        if not isinstance(used, (int, float)) or not math.isfinite(used):
            continue
        entries.append(f"{name} {used:.0f}%{'⚠' if used >= 80 else ''}")
    return "[agent usage 5h] " + " · ".join(entries) if entries else None


def _refresh():
    global _line, _updated_at, _refreshing
    line = None
    try:
        result = subprocess.run(
            [os.environ.get("AGENT_USAGE_CLIW", _CLI), "usage", "--window", "5h", "--json"],
            capture_output=True, text=True, check=True, timeout=30,
        )
        line = _format_usage(json.loads(result.stdout))
    except Exception:
        pass
    finally:
        with _lock:
            _line = line
            _updated_at = time.monotonic()
            _refreshing = False


def _cached_line():
    global _refreshing
    try:
        with _lock:
            line = _line
            if not _refreshing and (_updated_at is None or time.monotonic() - _updated_at >= _TTL):
                _refreshing = True
                try:
                    threading.Thread(target=_refresh, daemon=True).start()
                except Exception:
                    _refreshing = False
                    return None
            return line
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
