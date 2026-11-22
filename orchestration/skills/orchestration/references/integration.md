# Commits and integration

## Committing

- One commit per round that passes review, and push (do not ask). This lets you roll back any round.
- Stage only the reviewed paths. `git add -A` is forbidden (the worker may be editing other files at the same time).
- If the next round's edits are mixed in, stage only the reviewed diff with `git apply --cached <patch>` and check the blob hashes.
- Messages follow the repo's style (e.g. `type(scope): Japanese summary`). Confirm the hash yourself.

## Integrating

- Merge each feature into the integration branch as soon as its last phase passes. Do not wait for everything.
- Predict conflicts with `git merge-tree --write-tree --name-only A B`.
- When there is a conflict: in a new workspace, run `git merge --no-ff` and leave the markers in place → start a resolver worker (spec: `prompts.md`). Hermes does not resolve it.
- Long-running tasks: commit wip → `git merge main` in the workspace → if it conflicts, add an extra instruction for the same worker that names main's invariant.
- Run the full suite on the integrated tree (each side passing alone proves nothing).
- If it fails only after integration: check that it passes on the previous tip in a throwaway worktree → abort → merge the integration branch into the feature side → hand a regression fix task to a new worker (never weaken the test).
- Dependent tasks pick up the integrated work via step 0 of their next phase.
