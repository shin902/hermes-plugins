# Prompts sent to workers (one line each)

Put long instructions in the spec file and send only one line (many TUIs submit on the first newline). Every one-line send that starts new work ends with the forbid-subagents line, except for agy on an orchestrator model (e.g. `gemini-pro-orchestrator-neon`), which is meant to use subagents.

| Situation | One line |
|---|---|
| Start | `Read .build-logs/TASK.md in this worktree and complete the task as described there. Do only the phase marked 【現在の指示】, then stop and report in Japanese. Do not commit. Do not use subagents.` |
| Model that thinks for a long time (add at the end) | `Do not use a todo list tool; write files early.` |
| Forbid subagents (always, at the end) | `Do not use subagents (the Task/Agent tool or delegate_task); do all the work yourself in this session.` |
| Next phase | `Coordinator: Phase X reviewed and committed (<hash>). Re-read the top block of .build-logs/TASK.md and do PHASE Y only, then stop and report. Do not commit.` |
| Spec change | `Coordinator correction: read the 追加指示 block at the end of .build-logs/TASK.md; it overrides the instructions above.` |
| Review findings | `Coordinator review: fix the following in this phase, then stop and report. Do not commit. 1) ... 2) ...` |
| Resume with edits in progress | `Continue from the current edits.` |
| Resume with nothing written | `Re-read TASK.md, do PHASE N only, prefer writing files early over long deliberation.` |
| Ended at the output limit | `Write <file> with its test as your FIRST tool call, then the next file, compiling after each.` |
| Write failed because the file is too large | `Split into several files under ~250 lines each, one write per file.` |
| Repeating the same failing test | Stop it → write `.build-logs/FIX-<phase>.md` that changes the oracle or fixture, limited to 1 full run → `Read .build-logs/FIX-<phase>.md and follow it.` |
| Approval of out-of-scope work | `Coordinator: approved — <what>. Proceed.` / `Coordinator: rejected — <reason>. Do <alternative>.` |
| Question | Answer with the recommended option and report what it was waiting on |

## Conflict resolution worker (in the spec)

- The intent of each side, per symbol, and which side's structure wins
- "Keep every test from both sides", plus the expected test count
- The conflict-marker grep must come back empty
- Pin the resources it uses (simulators, ports, build directory); no git add / commit
