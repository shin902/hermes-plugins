"""Deterministic Chinese-contamination cleanup for Japanese replies.

Port of ``sanitizeChineseContamination`` in note-taking ``src/main/notes/harness.ts``.
Fenced code blocks and inline code spans are left untouched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .tables import CONTEXTUAL_PAIRS, PHRASE_PAIRS, SIMPLIFIED_CHAR_MAP


def _alternation(pairs: tuple[tuple[str, str], ...]) -> re.Pattern[str]:
    keys = sorted((k for k, _ in pairs), key=len, reverse=True)
    return re.compile("|".join(re.escape(k) for k in keys))


_PHRASE_DICT = dict(PHRASE_PAIRS)
_CONTEXTUAL_DICT = dict(CONTEXTUAL_PAIRS)
_PHRASE_RE = _alternation(PHRASE_PAIRS)
_CONTEXTUAL_RE = _alternation(CONTEXTUAL_PAIRS)
_SIMPLIFIED_RE = re.compile("[" + "".join(re.escape(c) for c in SIMPLIFIED_CHAR_MAP) + "]")
_FENCE_RE = re.compile(r"^\s*```")
_INLINE_CODE_RE = re.compile(r"(`[^`\n]+`)")


@dataclass(frozen=True)
class SanitizeResult:
    text: str
    count: int


def _sanitize_prose(segment: str) -> tuple[str, int]:
    count = 0
    has_simplified = _SIMPLIFIED_RE.search(segment) is not None

    def phrase(m: re.Match[str]) -> str:
        nonlocal count
        count += len(m.group(0))
        return _PHRASE_DICT[m.group(0)]

    def contextual(m: re.Match[str]) -> str:
        nonlocal count
        count += len(m.group(0))
        return _CONTEXTUAL_DICT[m.group(0)]

    def char(m: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return SIMPLIFIED_CHAR_MAP[m.group(0)]

    out = _PHRASE_RE.sub(phrase, segment)
    if has_simplified:
        out = _CONTEXTUAL_RE.sub(contextual, out)
    out = _SIMPLIFIED_RE.sub(char, out)
    return out, count


def sanitize(text: str) -> SanitizeResult:
    if not text:
        return SanitizeResult(text, 0)
    total = 0
    in_fence = False
    out_lines = []
    for line in re.split(r"\r?\n", text):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence:
            out_lines.append(line)
            continue
        segments = _INLINE_CODE_RE.split(line)
        for i in range(0, len(segments), 2):
            segments[i], n = _sanitize_prose(segments[i])
            total += n
        out_lines.append("".join(segments))
    return SanitizeResult("\n".join(out_lines), total)
