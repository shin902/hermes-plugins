"""Keep Qwen replies free of Chinese: a prompt instruction plus a deterministic rewrite.

Documented surfaces only:
- ``register_system_prompt_section``: the instruction, when a session starts on Qwen.
- ``pre_llm_call``: the same instruction per turn, when a session switched to Qwen later
  (the system prompt is frozen at session start).
- ``transform_llm_output``: replaces Chinese words and simplified characters in Qwen replies.
Other models are left alone.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict

from .sanitize import sanitize

LOGGER = logging.getLogger("zh-sanitize")
MODEL_RE = re.compile(r"qwen", re.IGNORECASE)
SECTION_ID = "zh-sanitize.japanese-only"
INSTRUCTION = (
    "日本語で書くときは、日本の常用漢字と自然な日本語だけを使ってください。"
    "中国語の簡体字・繁体字や中国語の語彙（例: 这样、进行、数据、建议、实现）は、"
    "コードと引用を除いて1文字も混ぜないでください。"
)

# Sessions whose current system prompt carries the instruction. Core runs the section
# callback only when it really builds the prompt (new session, compression, a resume whose
# model changed) and before pre_llm_call, so the last render per session is the truth.
# An in-process /model switch reuses the earlier render, so the mark stays as it was.
# Bounded; lost on restart, which only means a harmless duplicate in the user message.
_MAX_TRACKED = 2048
_covered: OrderedDict[str, None] = OrderedDict()
_lock = threading.Lock()


def is_qwen(model: object) -> bool:
    return isinstance(model, str) and MODEL_RE.search(model) is not None


def _set_covered(session_id: str, covered: bool) -> None:
    with _lock:
        if not covered:
            _covered.pop(session_id, None)
            return
        _covered[session_id] = None
        _covered.move_to_end(session_id)
        while len(_covered) > _MAX_TRACKED:
            _covered.popitem(last=False)


def _is_covered(session_id: str) -> bool:
    with _lock:
        return session_id in _covered


def system_section(session_info) -> str:
    qwen = is_qwen(session_info.get("model"))
    session_id = session_info.get("session_id")
    if isinstance(session_id, str) and session_id:
        _set_covered(session_id, qwen)
    return INSTRUCTION if qwen else ""


def pre_llm_call(session_id: str = "", model: str = "", **_kwargs) -> str | None:
    if not is_qwen(model) or (session_id and _is_covered(session_id)):
        return None
    LOGGER.info("zh-sanitize: per-turn instruction injected (model=%s)", model)
    return INSTRUCTION


def transform(response_text: str = "", model: str = "", **_kwargs) -> str | None:
    if not isinstance(response_text, str) or not is_qwen(model):
        return None
    result = sanitize(response_text)
    if result.count == 0 or result.text == response_text:
        return None
    LOGGER.info("zh-sanitize: replaced %d chars (model=%s)", result.count, model)
    return result.text


def register(ctx) -> None:
    ctx.register_system_prompt_section(SECTION_ID, system_section, max_chars=1000)
    ctx.register_hook("pre_llm_call", pre_llm_call)
    ctx.register_hook("transform_llm_output", transform)
