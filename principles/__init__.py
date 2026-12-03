"""principles — inject the PRINCIPLES.md link index into every new session.

* One system-prompt section: the global index plus the index of the project matched
  from the session cwd, both read from a Project Memory root. Principle bodies beside
  each index are disclosed progressively: the agent reads them on demand.
* ``post_tool_call`` counts reads of principle files so they can be pruned later.
* Skill ``principles:manage`` holds the rules for adding, merging and pruning.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from . import core

log = logging.getLogger(__name__)

MANAGE_DESCRIPTION = "Use when adding or pruning principles. Keep the index thin."


_CTX = None
_SKIP_SESSIONS: set[str] = set()  # cron sessions seen at render time; their reads are not usage
_CRON_PIDS: set[int] = set()  # cron jobs run in their own worker process; tool hooks there carry other ids


def _root():
    configured = None
    if _CTX is not None:
        try:
            configured = _CTX.get_config("projects_root")
        except Exception:
            log.exception("principles: get_config failed")
    return core.projects_root(configured)


def _gdir(root):
    configured = None
    if _CTX is not None:
        try:
            configured = _CTX.get_config("global_dir")
        except Exception:
            log.exception("principles: get_config failed")
    return core.global_dir(root, configured)


def section(session_info) -> str:
    try:
        if session_info.get("platform") == "cron":
            _CRON_PIDS.add(os.getpid())
            for key in ("session_id", "conversation_id"):
                if session_info.get(key):
                    _SKIP_SESSIONS.add(str(session_info[key]))
        root = _root()
        cwd = session_info.get("cwd") or None
        gdir = _gdir(root)
        text, dirs = core.render(cwd, root, gdir=gdir)
    except Exception:  # never break prompt construction
        log.exception("principles: render failed")
        return ""
    if not root:
        log.warning("principles: plugins.entries.principles.settings.projects_root is not set")
        return ""
    try:
        core.record_injection(dirs, core.usage_path(root, gdir), {
            "cwd": cwd or "", "profile": session_info.get("profile_name", ""),
            "platform": session_info.get("platform", ""), "chars": len(text), "pid": os.getpid(),
            "session_id": str(session_info.get("session_id", "")),
            "conversation_id": str(session_info.get("conversation_id", ""))})
    except Exception:
        log.exception("principles: usage write failed")
    return text


def on_tool(tool_name: str = "", args=None, result: str = "", task_id: str = "", **_kw) -> None:
    if tool_name not in core.READ_TOOLS or not args:
        return
    try:
        ids = {str(v) for v in (task_id, _kw.get("session_id"), _kw.get("conversation_id")) if v}
        if ids & _SKIP_SESSIONS or os.getpid() in _CRON_PIDS:
            return  # the weekly review reads every file; it must not inflate usage
        paths = core.extract_paths(args)
        root = _root() if paths else None
        store = core.usage_path(root, _gdir(root)) if paths else None
        if store:
            core.record_reads(paths, store, {"pid": os.getpid(), "ids": sorted(ids), "kw": sorted(_kw)})
    except Exception:
        log.exception("principles: read tracking failed")


def register(ctx) -> None:
    global _CTX
    _CTX = ctx
    ctx.register_system_prompt_section(core.SECTION_ID, section, max_chars=core.SECTION_MAX)
    ctx.register_hook("post_tool_call", on_tool)
    root = Path(__file__).resolve().parent / "skills"
    ctx.register_skill("manage", root / "manage" / "SKILL.md", MANAGE_DESCRIPTION)
