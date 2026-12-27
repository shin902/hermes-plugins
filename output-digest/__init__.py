"""output-digest — shrink long tool results and keep the full text in spillover.

Documented surfaces only:
- ``transform_tool_result``: replace long results with head/tail/error lines and a path.
- ``post_tool_call``: record when a tool call names a spill file we announced.
- ``pre_llm_call`` / ``on_session_start``: learn which sessions are cron (platform kwarg).
"""

from __future__ import annotations

import json
import threading
from collections import OrderedDict

from . import digest

_CTX = None
_MAX_TRACKED = 2048
_LOCK = threading.Lock()
_CRON_SESSIONS: OrderedDict[str, None] = OrderedDict()
_KNOWN_PATHS: OrderedDict[str, str] = OrderedDict()


def _threshold() -> int:
    if _CTX is None:
        return digest.DEFAULT_THRESHOLD
    try:
        return digest.valid_threshold(_CTX.get_config("threshold_bytes", digest.DEFAULT_THRESHOLD))
    except Exception:
        return digest.DEFAULT_THRESHOLD


def _extra_excludes() -> list[str]:
    if _CTX is None:
        return []
    try:
        return digest.valid_excludes(_CTX.get_config("exclude_tools", []))
    except Exception:
        return []


def _remember(store: OrderedDict, key: str, value=None) -> None:
    with _LOCK:
        if value is None:
            store[key] = None
        else:
            store[key] = value
        store.move_to_end(key)
        while len(store) > _MAX_TRACKED:
            store.popitem(last=False)


def _is_cron(session_id) -> bool:
    if not session_id:
        return False
    with _LOCK:
        return str(session_id) in _CRON_SESSIONS


def note_platform(session_id: str = "", platform: str = "", conversation_id: str = "", **_kw):
    try:
        if isinstance(platform, str) and platform.strip().lower() == "cron":
            key = session_id or conversation_id
            if key:
                _remember(_CRON_SESSIONS, str(key))
    except Exception:
        pass
    return None


def _remember_paths(paths) -> None:
    for path in paths:
        if path:
            with _LOCK:
                _KNOWN_PATHS[path] = path.rsplit("/", 1)[-1]
                _KNOWN_PATHS.move_to_end(path)
                while len(_KNOWN_PATHS) > _MAX_TRACKED * 2:
                    _KNOWN_PATHS.popitem(last=False)


def _matching_paths(blob: str) -> list[str]:
    with _LOCK:
        return [path for path, name in _KNOWN_PATHS.items() if name and name in blob]


def transform_tool_result(tool_name="", args=None, result="", tool_call_id="", session_id="", status="", **_kw):
    try:
        cron = _is_cron(session_id) or _is_cron(_kw.get("conversation_id"))
        got = digest.digest_result(
            tool_name, result, tool_call_id,
            threshold_bytes=_threshold(), exclude=_extra_excludes(), cron=cron,
        )
        if got is None:
            return None
        final_text, final_path, paths, tool, original_bytes, digest_bytes = got
        digest.append_event({
            "ts": digest.now_iso(), "event": "digest", "session_id": session_id or "",
            "tool_call_id": tool_call_id, "tool": tool,
            "bytes": original_bytes, "digest_bytes": digest_bytes, "path": final_path,
        })
        _remember_paths(paths)
        return final_text
    except Exception:
        return None


def post_tool_call(tool_name="", args=None, session_id="", **_kw):
    try:
        try:
            blob = json.dumps(args, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return None
        if not isinstance(blob, str):
            return None
        seen = set()
        tool = digest.normalize_tool(tool_name)
        for path in _matching_paths(blob):
            if path in seen:
                continue
            seen.add(path)
            digest.append_event({
                "ts": digest.now_iso(), "event": "readback",
                "session_id": session_id or "", "tool": tool, "path": path,
            })
    except Exception:
        pass
    return None


def register(ctx) -> None:
    global _CTX
    _CTX = ctx
    ctx.register_hook("transform_tool_result", transform_tool_result)
    ctx.register_hook("post_tool_call", post_tool_call)
    ctx.register_hook("pre_llm_call", note_platform)
    ctx.register_hook("on_session_start", note_platform)
