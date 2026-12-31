---
name: orchestration
description: "Use when delegating work. Dev goes to CLI workers only."
version: 0.5.0
author: Shin (shin902), Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [orchestration, delegation, subagents, review, workflow]
    related_skills: [orchestration:cli-workers]
---

# Orchestration

The workflow for handing work to CLI agents (and, outside development, to subagents). This skill is authoritative for the workflow (splitting, specs, monitoring policy, review, commits, cleanup). Concrete commands for driving CLI workers (Claude Code, dsh, agy, codex, opencode via `cliw`) live in `orchestration:cli-workers`; where the two disagree, this skill wins.

## Choosing

Work that is too heavy for the main model goes to a CLI agent or, outside development, a subagent.

- **Development never uses subagents** (`delegate_task`, any route, including `sonnet` and `worker`). This covers implementation, tests, debugging, investigation for a fix and conflict resolution. Exception: plan review stays on Hermes's own reviewer subagent (`references/review-checklist.md`). Code review of a diff goes to codex review via cliw (table below). Reason: a Hermes subagent carries the Hermes harness (hindsight recall, memory, plugin context, the skills index), which adds nothing to coding and dilutes the context; a stock coding harness (pure harness) does the job better. Do not use `advanced-delegation:model-routing` for development either.
- **CLI agent**: all development work except the review exception above. Pick the worker by what the task is (all routing criteria live here):

| Task | Worker | How to brief |
|---|---|---|
| General coding (implementation, tests, fixes) | One of: opencode `--agent opencode` (pinned to `opencode/deepseek-v4.1-flash-free`, free), dsh `--agent dsh` (deepseek v4.1 flash, Command Code credits), codex `--agent codex --model gpt-6.1-terra`. Pick by usage (below); codex needs a git cwd. | Normal spec (`references/task-spec.md`). |
| UI implementation | Claude Code on Sonnet (`--agent claude --model sonnet`). Never another model. | Normal spec. |
| Kernel optimization and performance review of any implementation (caching, I/O, algorithms, parallelism, kernels) | agy Orchestrator (`--agent agy --model gemini-pro-orchestrator-neon`). The cwd is the repo of the app being worked on, chosen by Hermes from the conversation; never a fixed path or a candidate list. Weekly cron `agy パフォーマンスレビュー（週1）` does the same from recent sessions. | Give only the repo and the goal. No checklist, no order of investigation, no suspected spots: the main model's guesses narrow its search. The root-cause rule below does not apply. |
| Prior-art and existing-technology research, understanding a large codebase | agy Gemini 4 Neon (`gemini-4-neon-<effort>`) or Gemini 4 Hydrogen (`gemini-4-hydrogen-<effort>`); low hallucination. Choose by agy usage. | Goal and scope only. |
| Code review of a diff (PR, branch, commit, uncommitted), second opinion on code | codex review: `--agent codex --model gpt-6.3-astra --review` with `--base REF`, `--commit SHA` or `--uncommitted` (`orchestration:cli-workers`). | Target only. Custom review instructions replace the target (see cli-workers). Re-rate every finding yourself (`references/review-checklist.md`). |
| Plan review | Hermes reviewer (exception above). | `references/review-checklist.md`. |

**Usage.** Every main-agent turn carries `[agent usage] claude 5h N% w N% · …` (plugin `agent-usage`; used percent of the 5-hour (`5h`) and weekly (`w`) windows, `⚠` at 80% or more). Do not start a long task on an agent marked `⚠` in either window; pick another row option. When a worker stops on a 429, read which window ran out (and its reset) from `cliw usage` before telling the user or scheduling a resume. Check one agent by hand with `cliw usage [AGENT]` (5h and weekly). dsh and opencode have no window quota and are not listed; a dsh `QUOTA` error means Command Code credits ran out.

- **Subagent**: only non-development work that depends on the Hermes harness (researching Hermes session history, etc.).

After an agy report, the main agent reviews it for gaps (paths it did not trace, claims with no `path:line`, untested assumptions, cheap config-only options it skipped) and sends follow-ups for them in the same session.

## Rules

- The main agent does not implement. It reviews and orchestrates only. App code (including tests, conflict resolution and fixes from review findings) all goes to the worker; the main agent writes only the spec, monitoring scripts and the final report.
- One task = one workspace = one worker. Split by independent concern; a single cross-cutting change stays one task.
- Run independent tasks in parallel without asking, each in its own git worktree and branch, and merge every branch back at the end (the user's standing request). Pending tasks that do not depend on the running ones start now, not after.
- Medium and large tasks (work that takes two or more PRs) go through an integration branch, never stage by stage into `main` (the user's standing request). Create it before the first worker starts: `references/integration.md` (Branches and PRs).
- Give each task its editable files. If a shared file is unavoidable, also fix the owning functions and areas by name.
- Set an expected finish time for every dispatch, from measured durations (past turns, test and CI runs), and tell the user. Wait with `python3 <skill_dir>/scripts/worker_wait.py CLIW ID --timeout SECONDS` in the background with notify: it also returns when the CLI exits with an error or its output stalls for 4 minutes. Give it the expected time, not hours. When it returns early or the time passes, check the last output time, changed files and child processes: `phase running` alone does not show progress, and a hung test looks the same.
- The expected time is for the main agent's own check only. Never write a deadline, a "run the tests once" or a "stop after N failures" cap into a worker's spec: workers read it as permission to stop with the work unfinished. Say "keep going until every item is done and the tests pass"; stop only on a design conflict.
- Size verification to the risk. Fix a race by forcing the order and run the test once; do not ask for hundreds of repeats. Run the full suite once, after the last merge, not per step.
- Small phases: review each one before sending the next. Write "stop after this phase and report" in the spec.
- Unrelated tasks and tasks that do not depend on earlier context go to a new session. Reuse a session only for follow-ups to the same task.
- Decide low-stakes details yourself, write them into the spec, and list them in the status message.
- For bugs, the main agent does the root-cause investigation (read-only) and writes `path:line` and the mechanism into the spec. Exception: performance and kernel work routed to agy (see Choosing).
- Review checks only whether requirements are met, plus obvious P1 bugs and vulnerabilities. The results of actually running it are the source of truth.
- Docs-only changes in the user's own repos: no PR, push straight to `main` after gitleaks. This does not cover code, config or skill files.
- Never merge or deploy any other PR, however small, before its review has finished on the current head, and never chain `gh pr create` with `gh pr merge`. With `GOOD` and no earlier finding left, merge without asking, `main` included; with findings, report and wait for the user. Read `references/integration.md` (waiting for the review) before opening one.
- Commit and push each round that passes review, without asking. Stage only the reviewed paths (`git add -A` is forbidden).
- Clean up every time, without being told.

## Procedure

1. Investigate and split: `references/decomposition.md`
2. Write the spec: `references/task-spec.md`, `templates/TASK.md`
3. Dispatch: `references/cli-worker.md` (non-development subagents: `references/subagent.md`), prompts in `references/prompts.md`
4. Review: `references/review-checklist.md`
5. Commit and integrate: `references/integration.md`
6. Clean up: `references/cleanup-and-safety.md`
