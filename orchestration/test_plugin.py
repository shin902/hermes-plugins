"""orchestration registers exactly its skills and the foreground-sleep block."""

import importlib.util
import re
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent


class Recorder:
    def __init__(self):
        self.skills = []
        self.hooks = {}

    def register_skill(self, name, path, description=""):
        self.skills.append((name, Path(path), description))

    def register_hook(self, name, callback):
        self.hooks[name] = callback

    def __getattr__(self, attr):
        raise AssertionError(f"unexpected registration: {attr}")


def load():
    spec = importlib.util.spec_from_file_location(
        "_orchestration_under_test", ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class OrchestrationTest(unittest.TestCase):
    def test_registers_skills_with_matching_frontmatter(self):
        ctx = Recorder()
        load().register(ctx)
        self.assertEqual([name for name, _, _ in ctx.skills], ["orchestration", "cli-workers"])
        for name, path, description in ctx.skills:
            text = path.read_text(encoding="utf-8")
            self.assertIn(f"\nname: {name}\n", text)
            self.assertIn(f'description: "{description}"', text)
            self.assertNotIn("orca-dsh-relay", text)
            self.assertNotIn("/home/", text)

    def test_every_linked_file_exists(self):
        for skill in (ROOT / "skills").iterdir():
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            for rel in set(re.findall(r"`((?:references|templates)/[^`]+)`", text)):
                self.assertTrue((skill / rel).is_file(), f"{skill.name}: {rel}")

    def test_blocks_foreground_sleeps_only(self):
        ctx = Recorder()
        load().register(ctx)
        self.assertEqual(list(ctx.hooks), ["pre_tool_call"])

        def blocked(command, **args):
            result = ctx.hooks["pre_tool_call"](tool_name="terminal", args={"command": command, **args}, task_id="t")
            return bool(result) and result["action"] == "block" and bool(result["message"])

        for command in [
            "sleep 40; cliw status x", "cd /tmp && sleep 1m", "make\nsleep 5", "while ! test -f x; do sleep 2; done",
            "bash -lc 'sleep 30 && ls'", "(sleep 3)", "/usr/bin/sleep 10", "X=1 sleep 10", "sleep infinity", "a & sleep 9",
        ]:
            self.assertTrue(blocked(command), command)
            self.assertFalse(blocked(command, background=True), command)
        for command in [
            "while ! test -f x; do sleep 0.05; done", "echo sleep 40", "git commit -m 'sleep 40; x'", "sleep 30 &",
            "grep -n sleep 5", "cat > f <<'E'\nsleep 40\nE\nls", "# sleep 40\nls", "echo 'unbalanced", "",
        ]:
            self.assertFalse(blocked(command), command)

        hook = ctx.hooks["pre_tool_call"]
        self.assertTrue(hook(tool_name="execute_code", args={"code": "import time\ntime.sleep(30)"}))
        self.assertIsNone(hook(tool_name="execute_code", args={"code": "time.sleep(0.2)\n# time.sleep(9)"}))
        self.assertIsNone(hook(tool_name="read_file", args={"path": "sleep 40"}))
        self.assertIsNone(hook(tool_name="terminal", args=None))


if __name__ == "__main__":
    unittest.main()
