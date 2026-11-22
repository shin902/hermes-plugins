# CLI worker (concepts only)

An external coding CLI started in a separate process or terminal. Concrete commands (`cliw run/wait/send/stop` for Claude Code and dsh) live in `orchestration:cli-workers`; this file decides how they are used.

## Launching

- One task = one workspace = one session. Launch a new one when the scope changes. Reuse a session only for follow-ups to the same task.
- If a model is specified, confirm the selection on screen before sending the task (an already-running session may not pick up a new default).
- Handle the startup dialogs (trust, permissions) by reading the screen. The default choice is often "exit".
- Put long instructions in the spec file and send only one line (`prompts.md`).
- About 15–20 s after sending, read the screen and confirm it is running. Do not trust the send receipt. If it is not running, resend once.
- Write the task → workspace → handle → pinned resources table to a state file (compaction drops it from context).

## Monitoring

- Use a background watcher that notifies you when something happens. Do not wait in the foreground with sleep.
- Detect "waiting on a question or approval" at the same priority as completion. A slow job is usually an unanswered question.
- When a notification arrives: read it → restart the watcher for the remaining workers first → then review.
- Leave out workers waiting for review (an idle handle makes the watcher exit immediately). Right after sending a new phase, delay the watcher until the screen updates.
- When adding or replacing a worker, stop only your own old watcher and start one watcher over the full set. Do not kill other sessions' watchers by name.
- Every one-line send gets a watcher too. When it fires, review and commit in the same turn.

## Telling stalls apart

| Symptom | Action |
|---|---|
| Slow but still writing files | Wait |
| Turn ended mid-way | Read the diff, then send the resume line |
| No output for a long time (hung) | Close it, open a new session, and pass along what it had found |
| Two turns in a row with nothing written | Hand over to a higher-tier model (per task only; the next task goes back to the default) |
| Quota exhausted | Commit what is finished, then hand over to another CLI |
| Reading huge logs on its own | Restart, and add "do not read it" to the spec |
| Repeating the same failing test | Stop it, and give it a fix spec that changes the oracle or fixture |
