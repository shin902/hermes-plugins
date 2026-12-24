---
name: cli-workers
description: "Use when handing a task to a CLI agent via cliw."
version: 1.0.0
author: Shin (shin902), Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [cli-agent, claude-code, dsh, agy, codex, opencode, delegation]
    related_skills: [orchestration:orchestration]
---

# CLI workers (Claude Code, dsh, agy, codex, opencode) via cliw

The commands for handing a task to Claude Code, dsh, agy (Antigravity CLI), codex or opencode. The workflow (splitting,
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
- Which worker and model gets which task (UI, kernel optimization, …) is decided
  only in `orchestration:orchestration` → Choosing.
- **agy runs only as its stock harness via `cliw --agent agy`** (unmodified
  `agy -p` per turn, agy's own tools). No shims, hooks, injected rules or system
  prompts, and never wire agy into Hermes as a model provider or reuse its OAuth
  token: the user forbids it (ban risk; Antigravity terms §6).
- **Give agy the goal, constraints and verification only, not a plan**: it
  measures bottlenecks and picks the approach itself (user preference).
- **Every Claude delegation prompt must forbid subagents**: include a line such as
  "Do not use subagents (the Task/Agent tool or delegate_task); do all the work
  yourself in this session." in the `cliw run` instruction and in any `cliw
  send`/`steer` that starts new work.

## Steps

1. Start: `terminal(background=true, notify=true)` with
   `cliw run --agent claude|dsh|agy|codex|opencode --cwd DIR --id ID [--permission-mode MODE] "instruction"`.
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

## Code review (codex)

`cliw run --agent codex --cwd REPO --id ID --model gpt-6.3-astra --review [--base REF | --commit SHA | --uncommitted] [--title T]`
runs `codex exec review --json` as the first turn (default target `--uncommitted`, default sandbox `read-only`).
Findings arrive as the turn's assistant message (`cliw log ID`). `cliw send` continues the same thread as a normal
turn, e.g. to ask about a finding.

- Codex refuses a target flag together with review instructions: pass either a target, or the instructions as the
  text with no target flag. cliw rejects the combination before starting.

## Usage

`cliw usage [AGENT ...]` prints the 5h and weekly used percent (claude, codex, agy-gemini, agy-claude-gpt);
`--window 5h|week`, `--json`. Agents without a window quota (dsh, opencode) are not listed.

## Pitfalls

- opencode runs `opencode acp` (ACP over stdio, opencode's own tools) and is pinned to
  `opencode/deepseek-v4.1-flash-free`; `--model` with another value is refused. One turn per
  `session/prompt`; `steer`/`interrupt` send `session/cancel`.
- codex refuses a cwd outside a git repo (`Not inside a trusted directory`); run it in a worktree.
- codex runs in `workspace-write`, which blocks all sockets, even listening on 127.0.0.1 (`EPERM`). Give tasks whose
  tests start a server, or that install packages, to opencode or dsh.
- dsh failing with `QUOTA` means Command Code credits ran out; use opencode or codex.

- dsh ignores `--model`; the model is the profile's `agent-default-model`.
- agy `--permission-mode`: `accept-edits`/`auto`/`plan` pass through as `--mode`;
  `yolo` (or `bypassPermissions`) maps to `--dangerously-skip-permissions`.
  stderr notices show in `cliw log` as `!! stderr:`. `--model` takes names
  from `agy models`.
- **Default is no approval for every agent** (claude `bypassPermissions`, dsh
  `danger-full-access`, agy `yolo`): workers exist to finish the job unattended
  and run inside the sandbox. Pass `--permission-mode` only to narrow it.
- **Run Claude workers as the PTY TUI via cliw, not `claude -p`.** `-p` is not
  banned: it counts as scripted use, which draws plan usage at a higher rate.
  The reason does not apply to `claude -p "..." --cloud <session-id>`, which only
  posts a message to an existing cloud session (e.g. Claude Duet).
- Workers sharing one `CLAUDE_CONFIG_DIR`: keep to 1–2 concurrent Claude
  workers (concurrent `.claude.json` writes untested).

## References

- `references/setup.md` — Claude/agy login, dsh upgrade and smoke test, credentials.
