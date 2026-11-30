#!/usr/bin/env python3
"""Print the principle index for a cwd, for harnesses outside Hermes (dsh, Claude Code).

    python3 -I render_cli.py [--cwd DIR] [--root PROJECTS_ROOT] [--hook-json]

Same selection and text as the Hermes `principles` plugin (core.render), with the
worker header. --hook-json reads a Claude Code hook payload on stdin and takes its
"cwd". Root: --root, else HERMES_PRINCIPLES_PROJECTS. Prints nothing when no index
applies. Usage is not recorded: the store counts Hermes sessions only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd")
    ap.add_argument("--root")
    ap.add_argument("--hook-json", action="store_true")
    args = ap.parse_args(argv)
    cwd = args.cwd
    if args.hook_json:
        try:
            cwd = json.load(sys.stdin).get("cwd") or cwd
        except ValueError:
            pass
    text, _ = core.render(cwd or os.getcwd(), core.projects_root(args.root),
                          core.WORKER_HEADER, "ファイル読み取りツール")
    if text:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
