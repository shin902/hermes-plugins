"""Pure helpers for the principles plugin (no Hermes imports, unit-testable).

Canonical store is a Project Memory root (``projects_root``), outside any git repository.
The global principles live in ``global_dir`` (setting ``global_dir`` / env
``HERMES_PRINCIPLES_GLOBAL``); unset, it is ``<projects_root>/principles`` when that has an
index, else ``<projects_root>/../principles`` (global principles are not a Project):

    <global_dir>/PRINCIPLES.md                       global link index (injected)
    <global_dir>/**/*.md                             global bodies / category indexes
    <projects_root>/<project>/principles/PRINCIPLES.md   project link index (injected)
    <projects_root>/<project>/principles/**/*.md         project bodies

The session cwd selects the project: the longest ``- Repository: <abs path>`` line in
``<project>/memory/project.md`` containing the cwd, else a cwd inside ``<projects_root>/<project>``,
else a project directory named like the cwd (case-insensitive).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

INDEX_NAME = "PRINCIPLES.md"
DIR_NAME = "principles"
SECTION_ID = "principles"
SECTION_MAX = 4000
PART_MAX = 1700  # per scope; header + 2 parts stay under SECTION_MAX
MANAGE_SKILL = "principles:manage"

HEADER = (
    "## プリンシプル\n"
    "判断や設計を迫られたら、ユーザーに聞く前に、まず下の原則で決められないか考える。"
    "当てはまる行があればリンク先を read_file で読んで従う。"
    "原則で決められないときは「原則の情報不足」として扱う。元に戻せる判断なら進めて報告し、"
    "戻せない判断だけ質問する。どちらの場合も、足すべき原則の案を1本添える。"
    "原則を追加・統合・整理するとき、ユーザーの答えから原則案を作るときは skill "
    f"`{MANAGE_SKILL}` を読む。「スキル」欄に挙がったスキルは、その作業の前に読む。"
)

# For CLI workers (dsh, Claude Code) that get the index through render_cli.py:
# they have no Hermes skills and run unattended, so the header names neither.
WORKER_HEADER = (
    "## プリンシプル\n"
    "判断や設計を迫られたら、まず下の原則で決められないか考える。"
    "当てはまる行があればリンク先のファイルを読んで従う。"
    "原則で決められないときは「原則の情報不足」として扱う。元に戻せる判断なら進めて報告し、"
    "戻せない判断は実行せずに報告する。どちらの場合も、足すべき原則の案を1本添える。"
)

_LINK = re.compile(r"\]\(([^)\s]+)\)")
_PATH = re.compile(r"(/[^\s\"'`<>|;&(){}\[\]]*?/" + DIR_NAME + r"/[^\s\"'`<>|;&(){}\[\]]+?\.md)(?![\w.-])")
_REPO = re.compile(r"^\s*-\s*Repository:\s*`?(/[^`\s]+)`?\s*$", re.M)
READ_TOOLS = frozenset({"read_file", "terminal", "execute_code"})


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def projects_root(configured: str | None = None) -> Path | None:
    """Project Memory root: plugin setting ``projects_root`` (passed in by register), else env."""
    value = configured or os.environ.get("HERMES_PRINCIPLES_PROJECTS")
    return Path(value) if value else None


def global_dir(root: Path | None, configured: str | None = None) -> Path | None:
    """Directory of the global (all-project) principles."""
    value = configured or os.environ.get("HERMES_PRINCIPLES_GLOBAL")
    if value:
        return Path(value)
    if not root:
        return None
    legacy = root / DIR_NAME
    if (legacy / INDEX_NAME).is_file():
        return legacy
    return root.parent / DIR_NAME


def usage_path(root: Path | None = None, gdir: Path | None = None) -> Path | None:
    """Usage store beside the global index, so no Hermes-home lookup is needed."""
    env = os.environ.get("HERMES_PRINCIPLES_USAGE")
    if env:
        return Path(env)
    root = root or projects_root()
    gdir = gdir or global_dir(root)
    return gdir / ".usage.json" if gdir else None


def _within(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def project_dir(cwd: str | os.PathLike | None, root: Path) -> Path | None:
    if not cwd or not root.is_dir():
        return None
    try:
        here = Path(cwd).resolve()
    except OSError:
        return None
    projects = [d for d in root.iterdir() if d.is_dir() and d.name != DIR_NAME and not d.name.startswith(".")]
    best: tuple[int, Path] | None = None
    for d in projects:
        try:
            text = (d / "memory" / "project.md").read_text(encoding="utf-8")
        except OSError:
            continue
        for repo in _REPO.findall(text):
            r = Path(os.path.normpath(repo))
            if _within(here, r) and (best is None or len(str(r)) > best[0]):
                best = (len(str(r)), d)
    if best:
        return best[1]
    for d in projects:
        if _within(here, d.resolve()):
            return d
    # Name match on the cwd itself only: parents such as ghq/<owner> would misfire.
    names = {d.name.lower(): d for d in projects}
    return names.get(here.name.lower())


def absolutize_links(text: str, base: Path) -> str:
    def sub(m: re.Match) -> str:
        target = m.group(1)
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith(("#", "/")):
            return m.group(0)
        path, _, frag = target.partition("#")
        resolved = os.path.normpath(str(base / path))
        return f"]({resolved}{'#' + frag if frag else ''})"
    return _LINK.sub(sub, text)


def clip(text: str, limit: int, index: Path) -> str:
    if len(text) <= limit:
        return text
    note = (f"\n[…{index} が注入上限 {limit} 字を超えたため以降を省略。"
            f"全文は read_file で読み、skill `{MANAGE_SKILL}` に従って整理する]")
    return text[: max(0, limit - len(note))].rstrip() + note


def render_part(label: str, pdir: Path, reader: str = "read_file") -> str:
    index = pdir / INDEX_NAME
    try:
        body = index.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if not body:
        return ""
    return clip(f"### {label}（{index}）\nリンクは {pdir}/ からの相対パス。読むときは絶対パスにして {reader} に渡す。\n{body}",
                PART_MAX, index)


def scopes(cwd: str | None, root: Path | None, gdir: Path | None = None) -> list[tuple[str, Path]]:
    if not root:
        return []
    out = [("共通", gdir or global_dir(root))]
    proj = project_dir(cwd, root)
    if proj:
        out.append((f"プロジェクト {proj.name}", proj / DIR_NAME))
    return [(label, d) for label, d in out if (d / INDEX_NAME).is_file()]


def render(cwd: str | None, root: Path | None, header: str = HEADER,
           reader: str = "read_file", gdir: Path | None = None) -> tuple[str, list[Path]]:
    parts, dirs = [header], []
    for label, pdir in scopes(cwd, root, gdir):
        part = render_part(label, pdir, reader)
        if part:
            parts.append(part)
            dirs.append(pdir)
    if not dirs:
        return "", []
    return "\n\n".join(parts)[:SECTION_MAX], dirs


def all_scope_dirs(root: Path, gdir: Path | None = None) -> list[Path]:
    dirs = [gdir or global_dir(root)] + sorted(d / DIR_NAME for d in root.iterdir() if d.is_dir() and d.name != DIR_NAME)
    return [d for d in dirs if (d / INDEX_NAME).is_file()]


def iter_principle_files(pdir: Path) -> Iterator[Path]:
    index = pdir / INDEX_NAME
    if index.is_file():
        yield index
    yield from sorted(p for p in pdir.rglob("*.md") if p.is_file() and p != index)


def extract_paths(args) -> set[str]:
    blob = args if isinstance(args, str) else " ".join(_strings(args))
    if f"/{DIR_NAME}/" not in blob:
        return set()
    return {m.group(1) for m in _PATH.finditer(blob)}


def _strings(value) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


# ---- usage store -------------------------------------------------------------------------------

@contextlib.contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(path.suffix + ".lock"), "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("files"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "files": {}}


def _save(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".usage-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _mtime(p: Path) -> str | None:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    except OSError:
        return None


def kind(p: Path) -> str:
    if p.name == INDEX_NAME:
        return "index"
    return "category" if (p.parent / p.stem).is_dir() else "principle"


def _touch(files: dict, p: Path, stamp: str) -> dict:
    entry = files.setdefault(str(p), {"first_seen": stamp, "reads": 0, "injected": 0, "modified": 0})
    m = _mtime(p)
    if m and entry.get("mtime") and entry["mtime"] != m:
        entry["modified"] = entry.get("modified", 0) + 1
    if m:
        entry["mtime"] = m
    entry["kind"] = kind(p)
    return entry


def record_injection(dirs: list[Path], store: Path, info: dict | None = None) -> None:
    stamp = now_iso()
    with _locked(store):
        data = load(store)
        data["last_render"] = {"at": stamp, "scopes": [str(d) for d in dirs], **(info or {})}
        for pdir in dirs:
            for p in iter_principle_files(pdir):
                entry = _touch(data["files"], p, stamp)
                if p == pdir / INDEX_NAME:
                    entry["injected"] = entry.get("injected", 0) + 1
                    entry["last_injected"] = stamp
        _save(store, data)


def record_reads(paths: Iterable[str], store: Path, reader: dict | None = None) -> int:
    hits = [Path(p) for p in paths if Path(p).is_file()]
    if not hits:
        return 0
    stamp = now_iso()
    with _locked(store):
        data = load(store)
        for p in hits:
            entry = _touch(data["files"], p, stamp)
            entry["reads"] = entry.get("reads", 0) + 1
            entry["last_read"] = stamp
        if reader:
            data["last_reader"] = {"at": stamp, **reader}
        _save(store, data)
    return len(hits)
