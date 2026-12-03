# principles

Injects a thin principle index into every new Hermes session and keeps usage data for pruning.

The canonical store is a Project Memory root (`projects_root` in
`<hermes root>/plugin-config/principles/config.json`, or `HERMES_PRINCIPLES_PROJECTS`):

- **Global**: `<global_dir>/PRINCIPLES.md`. `global_dir` is the setting of that name (or
  `HERMES_PRINCIPLES_GLOBAL`); unset, it is `<projects_root>/principles` when that holds an index, else
  `<projects_root>/../principles` (global principles are not a Project, so they may sit beside the root).
- **Project**: `<projects_root>/<name>/principles/PRINCIPLES.md`, where `<name>` is picked from the session cwd:
  the longest `- Repository: <abs path>` line in `<name>/memory/project.md` containing it, else a cwd inside
  `<projects_root>/<name>`, else a cwd folder named `<name>`.
- `PRINCIPLES.md` is a link list; bodies live beside it in the same `principles/` folder and are read on demand
  (relative links are rewritten to absolute paths in the prompt). No links into working directories are needed.
- One system-prompt section (`principles`, ≤4,000 chars; each scope is clipped at 1,700 with a note).
  Rendered once per new session, so prompt caching is untouched.
- `post_tool_call` counts reads (`read_file` / `terminal` / `execute_code` naming an existing principle file);
  each injection also records first-seen, mtime and modification count.
  Store: `<hermes root>/plugin-data/principles/usage.json` (override: `HERMES_PRINCIPLES_USAGE`).
- `render_cli.py`: prints the same index for harnesses outside Hermes (`--cwd`, or `--hook-json` for a
  Claude Code hook payload on stdin), with a worker header (no Hermes skill, no `read_file`). It does not
  record usage. Callers: the dsh plugin `hermes-config/cli-workers/dsh-principles/` and the sandbox Claude
  Code `SessionStart` hook.
- Skill `principles:manage`: rules for adding, merging and pruning.
- `report.py`: read-only report (usage table, over-budget index, orphans, broken links, never-read files).

    python3 -m unittest test_plugin -v
    hermes plugins validate ./principles
    hermes plugins doctor ./principles --ci
