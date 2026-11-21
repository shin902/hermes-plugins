"""Durable, atomic JSON file replacement.

Source: `_shared/atomic_json.py`. The file of this name inside a plugin is a copy written
by `_shared/sync.py`; edit the source and run that script, never the copy.
"""

import json
import os


def write_json(path, data, *, private=False):
    """Replace `path` with `data` so a crash leaves either the old or the new file.

    Writes a sibling temp file, fsyncs it, renames it over `path`, then fsyncs the
    directory. `private=True` creates the directory 0700 and the file 0600."""
    path.parent.mkdir(parents=True, exist_ok=True, **({'mode': 0o700} if private else {}))
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        if private:
            os.chmod(temp, 0o600)
        json.dump(data, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
