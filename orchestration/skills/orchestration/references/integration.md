# Commits and integration

## Committing

- One commit per round that passes review, and push (do not ask). This lets you roll back any round.
- Stage only the reviewed paths. `git add -A` is forbidden (the worker may be editing other files at the same time).
- If the next round's edits are mixed in, stage only the reviewed diff with `git apply --cached <patch>` and check the blob hashes.
- Messages follow the repo's style (e.g. `type(scope): Japanese summary`). Confirm the hash yourself.

## Branches and PRs

- Work that takes two or more PRs uses an integration branch. The user's words: 「絶対に中間層のブランチ作った方が良かった」「次の大規模・中規模タスクからそうするようにして」
  - "Two or more PRs" as the line for medium and large is Hermes's reading, not the user's words.
  1. Before the first worker starts, cut `integration/<topic>` from `main` and push it.
  2. Cut each stage's branch from it, and open each stage's PR with `--base integration/<topic>`. Review and merge rules are the same as for `main`.
  3. Bring `main` into it whenever `main` moves in the same area, so the last merge stays small.
  4. When every stage is in and the whole works together, open one PR from it to `main`. Deploy or restart the running app only after that merge.
  - Before relying on them, check that CI and the Codex review also run on a PR whose base is not `main` (a workflow may filter `pull_request` by branch).
  - If a task planned as one PR grows a second one, create the integration branch then.
- Development is issue-driven. The user's words: 「issue駆動開発だとありがたい」
  - Hermes's reading: open the issue before the worker starts, one per independently mergeable change, with a parent issue (GitHub sub-issues) when there are several. One PR per issue, and the PR names it. `Closes #N` only fires on a merge into the default branch, so close issues merged into an integration branch by hand.
- A single-PR change is cut from `main`. A feature branch under an integration branch is cut from that integration branch. If a branch has to sit on an unmerged PR, tell the user why and get an OK before cutting it.
- A PR that is part of the agreed plan is opened without asking. Any other new PR needs the user's OK first.
- The user's words on findings: 「普通はPRの指摘はPRに入れるのは常識」「そのPRに関する指摘は無視しないだろ普通」
  - Interpretation (Hermes's, not the user's words): this also covers bugs and flaky tests found while working on the PR. Ask "fix it in this PR?", not "separate matter, fix it?".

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

- `GOOD`: only says that Codex has nothing new on the current head, not that earlier findings were handled. Before merging, read every finding ever left on the PR (`gh api --paginate repos/OWNER/REPO/pulls/PR/comments`) and check each against the current code. If one is left, do not merge, even under a general "merge the GOOD ones": report it and ask. If none is left and CI has passed, merge it (into `main` too) and start the next planned implementation without asking (the user's standing request), then report both.
- `FINDINGS`: report them and ask whether to fix them. Do not fix them until the user asks, and do not merge the PR until the user has answered. Fixes go into the same PR.
- Only the user decides that a finding is not fixed. Never post "not fixing this" on a PR, or request another review to get past a finding, without that decision.
- `TIMEOUT` (exit 8): the last line says what was missing. Check the PR by hand.
- Merge only after both: the review is `GOOD` and every CI check on the current head has passed. A pending check blocks the merge, into an integration branch too, even when the same tests passed locally. Watch CI in the background (`gh pr checks PR --watch --fail-fast`, notify), report nothing when it passes, and fix a failure right away.
- After another push, start it again: a result for an older commit does not count.
- After a `@codex review` comment with no new push, the script returns the previous review of the same head at once. Instead poll in the background for a Codex reply newer than the comment. A finding arrives as a review; "no major issues" arrives only as an issue comment plus a 👍 reaction on your comment, which `gh event listen` for reviews never reports.
