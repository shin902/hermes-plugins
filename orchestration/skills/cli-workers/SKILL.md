---
name: cli-workers
description: "Use when handing a task to Claude Code, dsh or agy via cliw."
version: 1.0.0
author: Shin (shin902), Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [cli-agent, claude-code, dsh, agy, delegation]
    related_skills: [orchestration:orchestration]
---

# CLI workers (Claude Code, dsh, agy) via cliw

The commands for handing a task to Claude Code, dsh or agy (Antigravity CLI). The workflow (splitting,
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
- **agy runs only as its stock harness via `cliw --agent agy`** (unmodified
  `agy -p` per turn, agy's own tools). No shims, hooks, injected rules or system
  prompts, and never wire agy into Hermes as a model provider or reuse its OAuth
  token: the user forbids it (ban risk; Antigravity terms §6).
- **Every delegation prompt must forbid subagents**: include a line such as
  "Do not use subagents (the Task/Agent tool or delegate_task); do all the work
  yourself in this session." in the `cliw run` instruction and in any `cliw
  send`/`steer` that starts new work.

## Steps

1. Start: `terminal(background=true, notify=true)` with
   `cliw run --agent claude|dsh|agy --cwd DIR --id ID [--permission-mode MODE] "instruction"`.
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
   for the next turn; dsh and agy SIGINT the turn and re-run on the same session).
   Abort the turn only: `cliw interrupt ID`, then wait for `turn=interrupted`
   (Claude takes up to 4 s) before `send`.
5. Approval: `cliw status ID` shows awaiting → check `cliw screen` →
   `cliw approve ID [--deny]`.
6. Finish: `cliw stop ID` for every id; `cliw list` to spot leftovers.
   `cliw resume ID "…"` restarts on the saved session.

## Pitfalls

- dsh ignores `--model`; the model is the profile's `agent-default-model`.
- agy `--permission-mode`: `accept-edits`/`auto`/`plan` pass through as `--mode`;
  `yolo` (or `bypassPermissions`) maps to `--dangerously-skip-permissions`.
  stderr notices show in `cliw log` as `!! stderr:`. `--model` takes names
  from `agy models`.
- **Default is no approval for every agent** (claude `bypassPermissions`, dsh
  `danger-full-access`, agy `yolo`): workers exist to finish the job unattended
  and run inside the sandbox. Pass `--permission-mode` only to narrow it.
- **Never use `claude -p` / print mode.** Claude runs only as the PTY TUI via cliw
  (user's rule: `-p` just burns usage).
- Workers sharing one `CLAUDE_CONFIG_DIR`: keep to 1–2 concurrent Claude
  workers (concurrent `.claude.json` writes untested).

## References

- `references/setup.md` — Claude/agy login, dsh upgrade and smoke test, credentials.
- `references/agy-neon.md` — agy の Gemini 4 Neon の特性と頼み方（カーネル最適化・性能解析は細かく指示しない）。
