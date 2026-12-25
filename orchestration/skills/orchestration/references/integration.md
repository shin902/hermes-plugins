# Commits and integration

## Committing

- One commit per round that passes review, and push (do not ask). This lets you roll back any round.
- Stage only the reviewed paths. `git add -A` is forbidden (the worker may be editing other files at the same time).
- If the next round's edits are mixed in, stage only the reviewed diff with `git apply --cached <patch>` and check the blob hashes.
- Messages follow the repo's style (e.g. `type(scope): Japanese summary`). Confirm the hash yourself.

## Branches and PRs

- Cut new branches from `main`. A feature branch under an integration branch is cut from that integration branch. If a branch has to sit on an unmerged PR, tell the user why and get an OK before cutting it.
- A PR that is part of the agreed plan is opened without asking. Any other new PR needs the user's OK first.
- Review findings, and bugs or flaky tests found while working on a PR, belong in that PR, not in a new one. Once the user agrees to a fix, add it to that branch. Before merging, settle every finding still waiting for an answer: merging first leaves a new PR as the only way to fix it.

## Integrating

- Merge each feature into the integration branch as soon as its last phase passes. Do not wait for everything.
- Predict conflicts with `git merge-tree --write-tree --name-only A B`.
- When there is a conflict: in a new workspace, run `git merge --no-ff` and leave the markers in place → start a resolver worker (spec: `prompts.md`). Hermes does not resolve it.
- Long-running tasks: commit wip → `git merge main` in the workspace → if it conflicts, add an extra instruction for the same worker that names main's invariant.
- Run the full suite on the integrated tree (each side passing alone proves nothing).
- If it fails only after integration: check that it passes on the previous tip in a throwaway worktree → abort → merge the integration branch into the feature side → hand a regression fix task to a new worker (never weaken the test).
- Dependent tasks pick up the integrated work via step 0 of their next phase.

## Waiting for the Codex review of a PR

Codex reviews a PR when it opens and again after each push. Start this right after either, in the background with `notify=true`, so the user does not have to announce the result:

`python3 <skill_dir>/scripts/codex_review_wait.py OWNER/REPO PR`

- `GOOD`: Codex left a thumbs-up on the current head. Merge it into its integration branch and start the next planned implementation without asking (the user's standing request), then report both. A PR into `main` still waits for the user.
- `FINDINGS`: report them. Do not fix them until the user asks.
- `TIMEOUT` (exit 8): the last line says what was missing. Check the PR by hand.
- After another push, start it again: a result for an older commit does not count.
