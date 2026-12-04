---
name: orchestration
description: "Use when handing work to subagents or CLI agents."
version: 0.4.0
author: Shin (shin902), Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [orchestration, delegation, subagents, review, workflow]
    related_skills: [orchestration:cli-workers]
---

# Orchestration

The workflow for handing work to subagents and CLI agents. This skill is authoritative for the workflow (splitting, specs, monitoring policy, review, commits, cleanup). Concrete commands for driving CLI workers (Claude Code, dsh, agy via `cliw`) live in `orchestration:cli-workers`; where the two disagree, this skill wins.

## Choosing

Work that is too heavy for the main model goes to a subagent or a CLI agent.

- **Subagent**: content that depends on the Hermes harness (researching Hermes session history, host-exec, etc.). host-exec is usable only by the main agent and subagents.
- **CLI agent**: coding tasks.

## Rules

- The main agent does not implement. It reviews and orchestrates only. App code (including tests, conflict resolution and fixes from review findings) all goes to the worker; the main agent writes only the spec, monitoring scripts and the final report.
- One task = one workspace = one worker. Split by independent concern; a single cross-cutting change stays one task.
- Give each task its editable files. If a shared file is unavoidable, also fix the owning functions and areas by name.
- Small phases: review each one before sending the next. Write "stop after this phase and report" in the spec.
- Unrelated tasks and tasks that do not depend on earlier context go to a new session. Reuse a session only for follow-ups to the same task.
- Decide low-stakes details yourself, write them into the spec, and list them in the status message.
- For bugs, the main agent does the root-cause investigation (read-only) and writes `path:line` and the mechanism into the spec.
- Review checks only whether requirements are met, plus obvious P1 bugs and vulnerabilities. The results of actually running it are the source of truth.
- Commit and push each round that passes review, without asking. Stage only the reviewed paths (`git add -A` is forbidden).
- Clean up every time, without being told.

## Procedure

1. Investigate and split: `references/decomposition.md`
2. Write the spec: `references/task-spec.md`, `templates/TASK.md`
3. Dispatch: `references/subagent.md` / `references/cli-worker.md`, prompts in `references/prompts.md`
4. Review: `references/review-checklist.md`
5. Commit and integrate: `references/integration.md`
6. Clean up: `references/cleanup-and-safety.md`
