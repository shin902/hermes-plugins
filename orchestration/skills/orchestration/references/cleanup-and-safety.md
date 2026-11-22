# Cleanup and safety

## Cleanup (every time, without being told)

1. Copy anything a later phase needs (`.build-logs/ref/` etc.) to `<scratch>/<job>/`. Removing the workspace removes `.build-logs/` too.
2. Close the worker sessions → remove the workspace → `git worktree prune` → delete the branch.
3. Confirm with `git worktree list` and the directory listing that nothing is left.
4. Stop the watchers, builds, simulators, and servers you started (by your own pid), and confirm with `ps`.
5. Do not touch sessions or processes you did not create.

## Safety

- Anything run against the user's device, own app, or real server: ask with `clarify` first.
- Do not test anything that pops OS permission dialogs (microphone, camera, location). Verify with fakes.
- Never hand credentials to a worker. Do not copy them.
- Do not add reviewers or outside CLIs nobody asked for.
- If an unexpected side effect happens: stop at once, report every command that ran first, and run nothing more.

## Final report

- What changed (commit hashes), what was verified (what you ran yourself), and what is left (including platforms that could not be verified)
- The list of fixed decisions (so the user can overrule them)
