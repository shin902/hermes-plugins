# Subagent

Non-development work only (see SKILL.md → Choosing). Coding, review and investigation for a fix go to a CLI worker, never to `delegate_task`.


- The child knows nothing. `context` must carry: the repo path, reference file paths, the files it may edit ("DO NOT touch X — another agent edits it concurrently"), "no git add/commit", fixed decisions, the exact test command, and the report language.
- If the spec is long, write it to `<workspace>/.build-logs/TASK.md` and point to it from `context`.
- Several tasks go in one call (they run in parallel).
- When two parallel tasks talk to each other, write the interface contract (URL, port, request/response JSON, error shape) into both contexts in identical wording.
- In acceptance, ask for one real end-to-end smoke run (start it for real, curl it, paste the output).
- After dispatching, give a one-line status and end the turn. Results arrive as a new message.

## Review gate

- Read the diff yourself and rerun the tests yourself. The child's reported counts are not the gate.
- Do a real smoke run yourself: one request that should pass and one that should be rejected, then stop it and confirm the process is gone.
