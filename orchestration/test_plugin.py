"""orchestration registers exactly its skills and nothing else."""

import importlib.util
import re
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent


class Recorder:
    def __init__(self):
        self.skills = []

    def register_skill(self, name, path, description=""):
        self.skills.append((name, Path(path), description))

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


if __name__ == "__main__":
    unittest.main()
