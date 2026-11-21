"""Read one named value from a .env file without sourcing it.

Source: `_shared/env_file.py`. The file of this name inside a plugin is a copy written
by `_shared/sync.py`; edit the source and run that script, never the copy.
"""

import re


def env_file_value(path, name):
    """The value of `NAME=value` (optionally `export`ed, optionally quoted) in the file
    at `path`, or None when the file is unreadable, the name is absent, or the value
    is empty. No other line is interpreted and nothing is executed."""
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return None
    pattern = re.compile(r'\s*(?:export\s+)?' + re.escape(name) + r'\s*=\s*(.*?)\s*')
    for line in text.splitlines():
        match = pattern.fullmatch(line)
        if match:
            value = match.group(1).strip('"\'')
            if value:
                return value
    return None
