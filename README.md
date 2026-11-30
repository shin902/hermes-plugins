# Hermes plugins

Source code for the native Hermes plugins used across profiles. Code only: which
profile installs or enables which plugin is configuration and lives in the private
`hermes-config` repository (each profile's `config.yaml` `plugins.enabled`/`disabled`,
plus the `plugins/<name>` symlinks into this checkout).

Each plugin has one canonical source at its root path (including
`model-providers/opencode-acp`); every profile links to that same directory.
Runtime state, credentials, audit logs and per-profile configuration (for example
`plugin-config/rss-monitor/`) stay outside Git. `omh` and `hermes-activity` are
installed from their upstream sources through the Hermes catalog, not from here.

Install into a profile and enable it:

    ln -s ~/ghq/github.com/shin902/hermes-plugins/<plugin> <profile-home>/plugins/<plugin>
    hermes -p <profile> plugins enable <plugin>

Code used by more than one plugin has one source in `_shared/`. A plugin directory must
stay self-contained (`hermes plugins validate` rejects links that leave it), so each
plugin carries a copy that only `_shared/sync.py` writes. Edit `_shared/<module>.py`, then:

    python3 _shared/sync.py
    python3 -m unittest test_shared_sync      # fails when a copy differs from its source

Hermes-facing lookups (profile home, install root, executable) go through
`_shared/hermes_runtime.py`, never a direct `hermes_constants` import or a bare `hermes`
argv; `test_hermes_runtime_usage.py` enforces it.

Checks:

    python3 -m unittest discover -s secbrief -p 'test_*.py' -v
    hermes plugins validate ./<plugin>
    hermes plugins doctor ./<plugin> --ci
