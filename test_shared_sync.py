"""`_shared/` is the only source of code used by more than one plugin.

Fails when a plugin's copy of a shared module differs from `_shared/` (someone edited
the copy, or edited `_shared/` without running `python3 _shared/sync.py`), or when a
shared module has fewer than two users.
"""

import importlib.util
from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('shared_sync', REPO / '_shared' / 'sync.py')
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)


class SharedSyncTests(unittest.TestCase):
    def test_copies_match_the_shared_source(self):
        self.assertEqual([str(p.relative_to(REPO)) for p in sync.stale()], [],
                         'run: python3 _shared/sync.py')

    def test_every_shared_module_has_at_least_two_users(self):
        modules = sync.modules()
        self.assertTrue(modules)
        for module in modules:
            with self.subTest(module=module.name):
                self.assertGreaterEqual(len(sync.copies(module)), 2, 'not shared; move it into its one plugin')

    def test_shared_modules_do_not_depend_on_their_location(self):
        # Each copy is loaded under its plugin's own package.
        for module in sync.modules():
            source = module.read_text(encoding='utf-8')
            with self.subTest(module=module.name):
                self.assertNotIn('from .', source)
                self.assertNotIn('__file__', source)


if __name__ == '__main__':
    unittest.main()
