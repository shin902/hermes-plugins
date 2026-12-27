"""Where Hermes lives: the active profile home, the installation root, the executable.

Source: `_shared/hermes_runtime.py`. The file of this name inside a plugin is a copy
written by `_shared/sync.py`; edit the source and run that script, never the copy.

`hermes_constants` is documented public plugin API (its whole module), so
`get_hermes_home` and `get_default_hermes_root` stay the authority. They are imported
inside each function, not at module import, so a context-local home override set after
this module was loaded still wins and a test that patches the function still applies.

Fallback policy: some files that use this module also run outside Hermes — cron scripts
(`session-title-status/monitor_script.py`) and tests loaded by path with a plain
`python3` — where `hermes_constants` cannot be imported. Only that missing module falls
back to `$HERMES_HOME`, else `~/.hermes`: the same rule `get_hermes_home` applies to a
POSIX process with no override. A `hermes_constants` that exists but fails to import
raises, because a broken Hermes is not silently replaced by a guess.

`hermes_executable` exists because a bare `hermes` argv[0] is resolved through PATH,
which need not be the executable installed for this Hermes.
"""

import os
from pathlib import Path
import shutil


def _hermes_constants():
    try:
        import hermes_constants
    except ModuleNotFoundError as exc:
        if exc.name != 'hermes_constants':
            raise
        return None
    return hermes_constants


def profile_home() -> Path:
    """Active profile home: `get_hermes_home()`, else `$HERMES_HOME`, else `~/.hermes`."""
    constants = _hermes_constants()
    if constants is not None:
        return Path(constants.get_hermes_home())
    return Path(os.environ.get('HERMES_HOME') or Path.home() / '.hermes')


def install_root() -> Path:
    """Root holding the default home and its `profiles/` directory."""
    constants = _hermes_constants()
    if constants is not None:
        return Path(constants.get_default_hermes_root())
    return Path(os.environ.get('HERMES_HOME') or Path.home() / '.hermes')


def hermes_executable() -> str:
    """Absolute path of the installed Hermes executable; raises when none is found.

    The known install layouts are tried before PATH, so a plugin never runs an
    unrelated `hermes` that happens to be earlier on PATH."""
    for candidate in (Path.home() / '.hermes/hermes-agent/.hermes/bin/hermes',
                      shutil.which('hermes'), '/usr/local/bin/hermes'):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise RuntimeError('hermes executable not found; install it or put it on PATH')
