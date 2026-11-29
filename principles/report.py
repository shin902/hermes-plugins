#!/usr/bin/env python3
"""Usage and hygiene report for principles (read-only).

    python3 -I report.py --projects <personal-context/projects> [--stale-days 30]

Lists every principles/**/*.md (global and per project) with reads,
injections, first-seen and modified times, then flags what to prune or merge:
index over budget, orphans (not reachable from PRINCIPLES.md), broken links,
and principles never read since they appeared.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


def links(md: Path) -> list[Path]:
    try:
        text = md.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
            continue
        p = Path(target) if target.startswith("/") else md.parent / target
        out.append(Path(os.path.normpath(p)))
    return out


def reachable(root: Path) -> tuple[set[Path], list[tuple[Path, Path]]]:
    seen, broken, todo = set(), [], [root / core.INDEX_NAME]
    while todo:
        md = todo.pop()
        if md in seen:
            continue
        seen.add(md)
        for target in links(md):
            if not target.exists():
                broken.append((md, target))
            elif target.suffix == ".md" and target.is_relative_to(root):
                todo.append(target)
    return seen, broken


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--projects", help="Project Memory root (default: $HERMES_PRINCIPLES_PROJECTS)")
    ap.add_argument("--stale-days", type=int, default=30)
    a = ap.parse_args(argv)
    proot = core.projects_root(a.projects)
    if not proot:
        print("--projects か HERMES_PRINCIPLES_PROJECTS で Project Memory ルートを指定する", file=sys.stderr)
        return 1
    data = core.load(core.usage_path(proot))
    roots = core.all_scope_dirs(proot)
    files = data["files"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=a.stale_days)
    for root in roots:
        index = root / core.INDEX_NAME
        size = len(core.render_part("x", root))  # what is actually injected, base-path line included
        print(f"## {root}\n")
        clipped = "注入上限" in core.render_part("x", root)
        print(f"- PRINCIPLES.md: 注入時 {size} 字（上限 {core.PART_MAX} 字"
              f"{'、超過して末尾が切れている' if clipped else ''}）")
        seen, broken = reachable(root)
        print("\n| file | kind | reads | last_read | injected | first_seen | mtime | modified |")
        print("|---|---|---|---|---|---|---|---|")
        flags = []
        for p in core.iter_principle_files(root):
            e = files.get(str(p), {})
            rel = p.relative_to(root)
            print(f"| {rel} | {e.get('kind', '-')} | {e.get('reads', 0)} | {e.get('last_read', '-')} | "
                  f"{e.get('injected', '-') if p == index else ''} | {e.get('first_seen', '-')} | "
                  f"{e.get('mtime', '-')} | {e.get('modified', 0)} |")
            if p not in seen:
                flags.append(f"孤立（PRINCIPLES.md から辿れない）: {rel}")
            fs = e.get("first_seen")
            if p != index and not e.get("reads") and fs and datetime.fromisoformat(fs) < cutoff:
                flags.append(f"{a.stale_days}日以上一度も読まれていない: {rel}")
        for src, target in broken:
            flags.append(f"リンク切れ: {src.relative_to(root)} → {target}")
        print("\n" + ("\n".join(f"- {f}" for f in flags) if flags else "- 指摘なし") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
