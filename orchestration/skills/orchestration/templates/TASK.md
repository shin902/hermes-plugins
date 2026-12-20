# TASK: <task name>

## 【現在の指示】Do only phase N, then stop and report
- Step 0: (leftovers from the previous phase, merging main, etc.)
- Step 1: ...
- Step 2: ...

## Background and goal
...

## Spec doc
- <path> is authoritative. For anything that contradicts it, do not decide; stop and report.

## Editable files
- path/a
- path/b (only `funcX` / `funcY`; `funcZ` belongs to another task)

## Files not to touch
- path/c (another agent is editing it at the same time)

## Fixed decisions
- ...

## Do not build
- ...

## Existing test changes allowed in advance
- `TestFoo.testBar`: the assertion `<old>` → `<new>` (it contradicts the new behaviour)
- Deleting other tests is allowed only when they become meaningless. Report the name and reason.

## Acceptance
- `<exact test command>` is green. Expected executed count: N
- Full test runs: at most 3 per phase. If still red, stop and report
- Do not build new verification tools
- Tests do not use the real device or real server (use fakes)

## Prohibited
- Commits, git add
- Subagents (Claude only)
- Reading terminal-history logs

## Report (in Japanese)
- Files changed
- Test results (command, executed count)
- Deleted or changed tests, with the reason
- Points you could not decide, and code added beyond the spec

## Phase N-1 (completed)
...
