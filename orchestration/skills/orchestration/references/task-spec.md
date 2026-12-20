# How to write the task spec (TASK.md)

Location: a path inside the workspace that is not tracked by git (e.g. `.build-logs/TASK.md`). If it is not in `.gitignore`, add it to `.git/info/exclude` (do not touch `.gitignore`). Template: `templates/TASK.md`.

## Required items

1. 【現在の指示】 only the current phase (at the top)
2. Background and goal
3. Editable files / files not to touch (with reason)
4. Fixed decisions / things not to build
5. Acceptance: the exact test command + the expected number of executed tests
6. Limits: at most 3 full test runs per phase; if still red, stop and report. Do not build new verification tools
7. Prohibitions: no commits, no git add, no subagents (except agy on an orchestrator model, which is meant to use them)
8. Report format and language

## Rules that work

- **Deterministic acceptance**: no screenshot judgements. For image or geometry work, use synthetic inputs generated in the test plus numeric thresholds. Performance timings are report-only.
- **Equivalence oracle**: for changes that add a cache or an incremental copy, assert equality with the original data after every mutation.
- **Pre-authorize contradicting tests**: grep for existing tests that contradict the new behaviour, and allow changing that exact assertion in advance. Otherwise the worker stops and waits for confirmation.
- **Restrict test deletion**: only tests made meaningless by the change, with the name and reason reported.
- **The spec doc is authoritative**: for anything that contradicts it, do not decide; stop and report.
- **Environment pitfalls**: write the exact command that works (a toolchain override, etc.) into the spec.
- **Pin parallel resources**: pin simulators, ports, and the build output directory per task.
- **Bugs**: Hermes writes the root cause into the spec with `path:line` and the mechanism. The worker only implements.
- **Reference implementations**: give the URL and have the worker fetch it into `.build-logs/ref/`.
- **Files that move or delete user data**: require "restore or keep it in a durable location on failure".

## Changing it mid-run

- Spec change while running: add a `## 追加指示（…上の指示より優先）` block and send one line pointing at it. Do not restart.
- Next phase: rewrite only the top 【現在の指示】 block, and keep earlier phases below marked `（完了済み）`.
- Leftovers found in review (dead code, etc.) become step 0 of the next phase.
