---
name: cli-workers
description: "Use when handing a task to Claude Code or dsh via cliw."
version: 1.0.0
author: Shin (shin902), Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [cli-agent, claude-code, dsh, delegation]
    related_skills: [orchestration:orchestration]
---

# CLI workers (Claude Code, dsh) via cliw

The commands for handing a task to Claude Code or dsh. The workflow (splitting,
TASK.md, monitoring policy, review, commits, cleanup) is
`orchestration:orchestration`; where the two disagree, that skill wins.
Install locations are environment-specific and live in a local skill.

`cliw` runs one runner process per worker (no shared daemon).

## Rules

- **Never run Claude headless** (`-p`/`--print`, `--input-format`/`--output-format
  stream-json`), not even for a quick test: the user's plan bills headless use at
  a multiplier. Run the TUI in a PTY. Non-model subcommands (`claude auth status`)
  are fine. Tell subagents this explicitly.
- Start Claude with `--permission-mode bypassPermissions` (cliw's own default
  is `acceptEdits`).
- **UI implementation goes to Claude Code on Sonnet**: `cliw run --agent claude
  --model sonnet …`. Do not hand UI work to dsh or to another model.
- **Every delegation prompt must forbid subagents**: include a line such as
  "Do not use subagents (the Task/Agent tool or delegate_task); do all the work
  yourself in this session." in the `cliw run` instruction and in any `cliw
  send`/`steer` that starts new work.

## Steps

1. Start: `terminal(background=true, notify=true)` with
   `cliw run --agent claude|dsh --cwd DIR --id ID [--permission-mode MODE] "instruction"`.
   Never `&`.
   The runner's last stdout line (`cliw ID: exit=… reason=… turns=…`) is the
   completion notice.
2. Watch: `cliw wait ID --until turn_end --timeout N` for a finished turn,
   `--until awaiting_approval` for an approval prompt (one state per call). Run
   it with `terminal(background=true, notify=true)` so it notifies instead of
   blocking. It also returns at once if the turn already ended after the last
   input.
3. Read: `cliw log ID --tail 40`; `cliw screen ID` for Claude dialogs and to
   confirm a sent line is actually running.
4. More work: `cliw send ID "…"`. Redirect: `cliw steer ID "…"` (Claude queues it
   for the next turn; dsh SIGINTs the turn and re-runs on the same session).
   Abort the turn only: `cliw interrupt ID`, then wait for `turn=interrupted`
   (Claude takes up to 4 s) before `send`.
5. Approval: `cliw status ID` shows awaiting → check `cliw screen` →
   `cliw approve ID [--deny]`.
6. Finish: `cliw stop ID` for every id; `cliw list` to spot leftovers.
   `cliw resume ID "…"` restarts on the saved session.

## Pitfalls

- dsh ignores `--model`; the model is the profile's `agent-default-model`.
- Workers sharing one `CLAUDE_CONFIG_DIR`: keep to 1–2 concurrent Claude
  workers (concurrent `.claude.json` writes untested).

## References

- `references/setup.md` — Claude login, dsh upgrade and smoke test, credentials.
