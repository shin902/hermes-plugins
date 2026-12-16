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

The workflow for handing work to CLI agents (and, outside development, to subagents). This skill is authoritative for the workflow (splitting, specs, monitoring policy, review, commits, cleanup). Concrete commands for driving CLI workers (Claude Code, dsh, agy via `cliw`) live in `orchestration:cli-workers`; where the two disagree, this skill wins.

## Choosing

Work that is too heavy for the main model goes to a CLI agent or, outside development, a subagent.

- **Development never uses subagents** (`delegate_task`, any route, including `sonnet` and `worker`). This covers implementation, tests, debugging, investigation for a fix, code review, second-opinion review, plan review and conflict resolution. Reason: a Hermes subagent carries the Hermes harness (hindsight recall, memory, plugin context, the skills index), which adds nothing to coding and dilutes the context; a stock coding harness (pure harness) does the job better. Do not use `advanced-delegation:model-routing` for development either.
- **CLI agent**: all development work. Pick the worker by what the task is (all routing criteria live here):

| Task | Worker | How to brief |
|---|---|---|
| UI implementation | Claude Code on Sonnet (`--agent claude --model sonnet`). Never dsh or another model. | Normal spec (`references/task-spec.md`). |
| Kernel optimization and general performance/optimization work (GPU kernels, quantized GEMM, MoE, memory-bandwidth analysis, profiling a slow path) | agy, Gemini 4 Neon (`--agent agy --model gemini-4-neon-<effort>`). It is better at this than the main model. | Give only the goal, environment, measured facts, constraints and the deliverable's shape. No checklist, no order of investigation, no suspected spots: the main model's guesses narrow its search. The root-cause rule below does not apply; Neon finds the cause. |
| Other coding, investigation, review (incl. second opinion), plan review | dsh or Claude Code, in a new session. | Normal spec. For review, give the diff range and `references/review-checklist.md` scope; the worker reports only. |

- **Subagent**: only non-development work that depends on the Hermes harness (researching Hermes session history, host-exec, etc.). host-exec is usable only by the main agent and subagents.

After a Neon report, the main agent reviews it for gaps (paths it did not trace, claims with no `path:line`, untested assumptions, cheap config-only options it skipped) and sends follow-ups for them in the same session.

## Rules

- The main agent does not implement. It reviews and orchestrates only. App code (including tests, conflict resolution and fixes from review findings) all goes to the worker; the main agent writes only the spec, monitoring scripts and the final report.
- One task = one workspace = one worker. Split by independent concern; a single cross-cutting change stays one task.
- Run independent tasks in parallel without asking, each in its own git worktree and branch, and merge every branch back at the end (the user's standing request). Pending tasks that do not depend on the running ones start now, not after.
- Give each task its editable files. If a shared file is unavoidable, also fix the owning functions and areas by name.
- Small phases: review each one before sending the next. Write "stop after this phase and report" in the spec.
- Unrelated tasks and tasks that do not depend on earlier context go to a new session. Reuse a session only for follow-ups to the same task.
- Decide low-stakes details yourself, write them into the spec, and list them in the status message.
- For bugs, the main agent does the root-cause investigation (read-only) and writes `path:line` and the mechanism into the spec. Exception: performance and kernel work routed to Neon (see Choosing).
- Review checks only whether requirements are met, plus obvious P1 bugs and vulnerabilities. The results of actually running it are the source of truth.
- Commit and push each round that passes review, without asking. Stage only the reviewed paths (`git add -A` is forbidden).
- Clean up every time, without being told.

## Procedure

1. Investigate and split: `references/decomposition.md`
2. Write the spec: `references/task-spec.md`, `templates/TASK.md`
3. Dispatch: `references/cli-worker.md` (non-development subagents: `references/subagent.md`), prompts in `references/prompts.md`
4. Review: `references/review-checklist.md`
5. Commit and integrate: `references/integration.md`
6. Clean up: `references/cleanup-and-safety.md`
