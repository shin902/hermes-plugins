"""principles: registration, rendering, read tracking and the report."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location(
        "_principles_under_test", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plugin = load()
core = sys.modules["_principles_under_test.core"]


class Recorder:
    def __init__(self, settings=None):
        self.sections, self.hooks, self.skills = [], [], []
        self.settings, self.asked = settings or {}, []

    def get_config(self, key, default=None):
        self.asked.append(key)
        return self.settings.get(key, default)

    def register_system_prompt_section(self, id, content, **kw):
        self.sections.append((id, content, kw))

    def register_hook(self, name, cb):
        self.hooks.append((name, cb))

    def register_skill(self, name, path, description=""):
        self.skills.append((name, Path(path), description))

    def __getattr__(self, attr):
        raise AssertionError(f"unexpected registration: {attr}")


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.root = self.tmp / "pc" / "projects"
        self.g = self.root / "principles"
        (self.g / "scope").mkdir(parents=True)
        self.repo = self.tmp / "ghq" / "owner" / "app-repo"
        (self.repo / "src").mkdir(parents=True)
        self.proj = self.root / "app"
        (self.proj / "memory").mkdir(parents=True)
        (self.proj / "memory" / "project.md").write_text(
            f"## リソース\n- Repository: `{self.repo}`\n- Repository: /Users/x/elsewhere\n", encoding="utf-8")
        (self.root / "owner").mkdir()
        self.store = self.tmp / "usage.json"
        self.env = mock.patch.dict(os.environ, {
            "HERMES_PRINCIPLES_PROJECTS": str(self.root), "HERMES_PRINCIPLES_USAGE": str(self.store)})
        self.env.start()
        self.addCleanup(self.env.stop)
        (self.g / "PRINCIPLES.md").write_text(
            "# P\n- [質問は許可ではない](scope/q.md): 質問されたとき\n- [外部](https://x.com/a)\n", encoding="utf-8")
        (self.g / "scope" / "q.md").write_text("body", encoding="utf-8")

    def project_index(self, text="- [p](a.md#x): when"):
        (self.proj / "principles").mkdir(exist_ok=True)
        (self.proj / "principles" / "PRINCIPLES.md").write_text(text, encoding="utf-8")


class RegisterTest(Env):
    def test_registers_section_hook_and_skill(self):
        ctx = Recorder()
        plugin.register(ctx)
        self.addCleanup(setattr, plugin, "_CTX", None)
        self.assertEqual([s[0] for s in ctx.sections], ["principles"])
        self.assertEqual(ctx.sections[0][2]["max_chars"], 4000)
        self.assertEqual([h[0] for h in ctx.hooks], ["post_tool_call"])
        name, path, desc = ctx.skills[0]
        self.assertEqual(name, "manage")
        text = path.read_text(encoding="utf-8")
        self.assertIn("\nname: manage\n", text)
        self.assertIn(f'description: "{desc}"', text)
        self.assertLessEqual(len(desc), 60)


class RenderTest(Env):
    def test_global_only_without_cwd(self):
        text, dirs = core.render(None, self.root)
        self.assertEqual(dirs, [self.g])
        self.assertIn("skill `principles:manage`", text)
        self.assertIn("](scope/q.md)", text)
        self.assertIn(f"リンクは {self.g}/ からの相対パス", text)
        self.assertIn("](https://x.com/a)", text)
        self.assertNotIn("### プロジェクト", text)

    def test_project_from_repository_line(self):
        self.project_index()
        text, dirs = core.render(str(self.repo / "src"), self.root)
        self.assertEqual(dirs, [self.g, self.proj / "principles"])
        self.assertIn(f"### プロジェクト app（{self.proj}/principles/PRINCIPLES.md）", text)
        self.assertIn("](a.md#x)", text)
        self.assertIn(f"リンクは {self.proj}/principles/ からの相対パス", text)
        self.assertLess(text.index("共通"), text.index("プロジェクト app"))

    def test_project_from_cwd_inside_project_dir_and_by_name(self):
        self.assertEqual(core.project_dir(str(self.proj / "memory"), self.root), self.proj)
        named = self.tmp / "work" / "APP"
        named.mkdir(parents=True)
        self.assertEqual(core.project_dir(str(named), self.root), self.proj)

    def test_parent_names_do_not_match(self):
        other = self.repo.parent / "unrelated"
        other.mkdir()
        self.assertIsNone(core.project_dir(str(other), self.root))  # parent "owner" is a project dir

    def test_project_without_principles_injects_global_only(self):
        self.assertEqual(core.render(str(self.repo), self.root)[1], [self.g])

    def test_oversized_index_is_clipped_with_note(self):
        (self.g / "PRINCIPLES.md").write_text("- 行\n" * 2000, encoding="utf-8")
        text, _ = core.render(None, self.root)
        self.assertLessEqual(len(text), core.SECTION_MAX)
        self.assertIn("注入上限", text)

    def test_nothing_to_inject(self):
        (self.g / "PRINCIPLES.md").unlink()
        self.assertEqual(core.render(str(self.repo), self.root), ("", []))
        self.assertEqual(plugin.section({"cwd": str(self.repo)}), "")
        self.assertEqual(json.loads(self.store.read_text())["last_render"]["scopes"], [])  # diagnosable

    def test_unconfigured_root_injects_nothing(self):
        os.environ.pop("HERMES_PRINCIPLES_PROJECTS")
        self.assertIsNone(core.projects_root())
        self.assertEqual(plugin.section({"cwd": ""}), "")

    def test_setting_wins_over_env(self):
        ctx = Recorder({"projects_root": str(self.root)})
        os.environ["HERMES_PRINCIPLES_PROJECTS"] = "/nonexistent"
        plugin.register(ctx)
        self.addCleanup(setattr, plugin, "_CTX", None)
        self.assertIn("### 共通", plugin.section({"cwd": ""}))
        self.assertEqual(ctx.asked, ["projects_root", "global_dir"])

    def test_global_outside_projects_root(self):
        moved = self.root.parent / "principles"
        self.g.rename(moved)
        text, dirs = core.render(None, self.root)
        self.assertEqual(dirs, [moved])
        self.assertIn(f"リンクは {moved}/ からの相対パス", text)
        self.assertEqual(core.all_scope_dirs(self.root)[0], moved)
        # the global dir is never mistaken for a project
        self.assertIsNone(core.project_dir(str(moved), self.root))

    def test_global_dir_setting(self):
        other = self.tmp / "elsewhere"
        other.mkdir()
        (other / "PRINCIPLES.md").write_text("- [x](x.md): y", encoding="utf-8")
        ctx = Recorder({"projects_root": str(self.root), "global_dir": str(other)})
        plugin.register(ctx)
        self.addCleanup(setattr, plugin, "_CTX", None)
        self.assertIn(f"### 共通（{other}/PRINCIPLES.md）", plugin.section({"cwd": ""}))

    def test_usage_store_lives_beside_global_index(self):
        os.environ.pop("HERMES_PRINCIPLES_USAGE")
        plugin.section({"cwd": str(self.repo), "profile_name": "default", "platform": "desktop"})
        data = json.loads((self.g / ".usage.json").read_text())
        self.assertEqual(data["last_render"]["scopes"], [str(self.g)])
        self.assertEqual(data["last_render"]["profile"], "default")


class WorkerCliTest(Env):
    """render_cli.py feeds dsh (plugin) and Claude Code (SessionStart hook)."""

    def run_cli(self, *args, stdin=""):
        import subprocess
        r = subprocess.run([sys.executable, "-I", str(ROOT / "render_cli.py"), "--root", str(self.root), *args],
                           input=stdin, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_cwd_selects_project_with_worker_header(self):
        self.project_index()
        out = self.run_cli("--cwd", str(self.repo / "src"))
        self.assertIn("### プロジェクト app", out)
        self.assertNotIn("principles:manage", out)
        self.assertNotIn("read_file", out)
        self.assertIn("ファイル読み取りツール", out)

    def test_hook_json_cwd_and_empty_root(self):
        self.project_index()
        self.assertIn("### プロジェクト app", self.run_cli("--hook-json", stdin=json.dumps({"cwd": str(self.repo)})))
        self.assertIn("### 共通", self.run_cli("--hook-json", stdin="not json"))
        (self.g / "PRINCIPLES.md").unlink()
        self.assertEqual(self.run_cli("--cwd", str(self.tmp)), "")


class UsageTest(Env):
    def test_section_records_injection_and_first_seen(self):
        plugin.section({"cwd": ""})
        plugin.section({"cwd": ""})
        files = json.loads(self.store.read_text())["files"]
        idx = files[str(self.g / "PRINCIPLES.md")]
        self.assertEqual((idx["injected"], idx["kind"]), (2, "index"))
        body = files[str(self.g / "scope/q.md")]
        self.assertEqual((body["reads"], body["kind"]), (0, "principle"))
        self.assertIn("first_seen", body)

    def test_reads_counted_from_read_and_terminal_only(self):
        q = self.g / "scope/q.md"
        plugin.on_tool("read_file", {"path": str(q)})
        plugin.on_tool("terminal", {"command": f"sed -n 1,20p '{q}'; cat {self.g}/PRINCIPLES.md"})
        plugin.on_tool("write_file", {"path": str(q), "content": "x"})
        plugin.on_tool("terminal", {"command": f"cat {self.g}/scope/missing.md"})
        plugin.on_tool("terminal", {"command": "ls"})
        files = json.loads(self.store.read_text())["files"]
        self.assertEqual(files[str(q)]["reads"], 2)
        self.assertEqual(files[str(self.g / "PRINCIPLES.md")]["reads"], 1)
        self.assertEqual(len(files), 2)

    def test_modification_counted(self):
        q = self.g / "scope/q.md"
        plugin.on_tool("read_file", {"path": str(q)})
        later = time.time() + 5
        os.utime(q, (later, later))
        plugin.on_tool("read_file", {"path": str(q)})
        self.assertEqual(json.loads(self.store.read_text())["files"][str(q)]["modified"], 1)

    def test_cron_reads_are_not_counted(self):
        q = str(self.g / "scope/q.md")
        with mock.patch.object(plugin.os, "getpid", return_value=111):  # cron worker process
            plugin.section({"cwd": "", "platform": "cron", "session_id": "cron-1", "conversation_id": "conv-1"})
            plugin.on_tool("read_file", {"path": q}, task_id="other-id")
        plugin.on_tool("read_file", {"path": q}, task_id="cron-1")
        plugin.on_tool("read_file", {"path": q}, task_id="", conversation_id="conv-1")
        plugin.on_tool("read_file", {"path": q}, task_id="desk-1")
        self.assertEqual(json.loads(self.store.read_text())["files"][q]["reads"], 1)
        plugin._CRON_PIDS.clear()

    def test_hook_never_raises(self):
        with mock.patch.object(core, "record_reads", side_effect=OSError("boom")):
            plugin.on_tool("read_file", {"path": f"{self.g}/PRINCIPLES.md"})


class ReportTest(Env):
    def test_report_flags_clipped_index(self):
        (self.g / "PRINCIPLES.md").write_text("- 行\n" * 2000, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("_principles_report2", ROOT / "report.py")
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        out = io.StringIO()
        with redirect_stdout(out):
            report.main([])
        self.assertIn("超過して末尾が切れている", out.getvalue())

    def test_flags_orphans_broken_links_and_stale(self):
        (self.g / "orphan.md").write_text("o", encoding="utf-8")
        (self.g / "scope" / "q.md").write_text("[x](gone.md)", encoding="utf-8")
        plugin.section({"cwd": ""})
        data = json.loads(self.store.read_text())
        for e in data["files"].values():
            e["first_seen"] = "2000-01-01T00:00:00+00:00"
        self.store.write_text(json.dumps(data))
        spec = importlib.util.spec_from_file_location("_principles_report", ROOT / "report.py")
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        out = io.StringIO()
        with redirect_stdout(out):
            report.main([])
        text = out.getvalue()
        self.assertIn("孤立（PRINCIPLES.md から辿れない）: orphan.md", text)
        self.assertIn("リンク切れ: scope/q.md", text)
        self.assertIn("30日以上一度も読まれていない: scope/q.md", text)
        self.assertNotIn("孤立（PRINCIPLES.md から辿れない）: scope/q.md", text)


if __name__ == "__main__":
    unittest.main()