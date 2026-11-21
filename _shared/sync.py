#!/usr/bin/env python3
"""Copy every `_shared/*.py` module over its copies inside the plugins.

A plugin directory has to be self-contained: `hermes plugins validate` rejects links
that leave it, and a plugin is installed as one directory. So each plugin that uses a
shared module carries a copy, and this script is the only thing that writes those
copies. `_shared/` is the source; never edit a copy.

    python3 _shared/sync.py           rewrite all copies from _shared/
    python3 _shared/sync.py --check   exit 1 and list the copies that differ

A copy is any file in the repository with the same name as a shared module. To use a
shared module in another plugin, copy it there once; from then on it is kept in sync.
`test_shared_sync.py` runs the check.
"""

import os
from pathlib import Path
import sys

SHARED = Path(__file__).resolve().parent
REPO = SHARED.parent
SKIP = {'_shared', 'node_modules', '__pycache__', '.git'}


def modules():
    return sorted(path for path in SHARED.glob('*.py') if path.name != Path(__file__).name)


def copies(module):
    found = []
    for directory, subdirectories, files in os.walk(REPO):
        subdirectories[:] = [d for d in subdirectories if d not in SKIP]
        if module.name in files:
            found.append(Path(directory) / module.name)
    return sorted(found)


def stale():
    """Copies whose content differs from the shared module, or that are not plain files."""
    return [copy for module in modules() for copy in copies(module)
            if copy.is_symlink() or copy.read_bytes() != module.read_bytes()]


def main(argv):
    different = stale()
    if '--check' in argv:
        for copy in different:
            print('out of sync:', copy.relative_to(REPO))
        return 1 if different else 0
    for copy in different:
        if copy.is_symlink():
            copy.unlink()
        copy.write_bytes((SHARED / copy.name).read_bytes())
        print('updated:', copy.relative_to(REPO))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
