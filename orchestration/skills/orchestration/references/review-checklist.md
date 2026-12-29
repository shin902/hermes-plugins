# Review checklist

Scope: requirements, P1 bugs, and vulnerabilities only. No style or nice-to-have points. The results of actually running it are the source of truth.

## Always

- [ ] Read `git diff`: has it changed any file it must not touch?
- [ ] Run the full suite yourself and it is green (do not trust the reported counts)
- [ ] Real smoke run: one request that should pass and one that should be rejected → stop it and confirm the process is gone
- [ ] grep for every symbol the report says it "deleted" or "replaced" (they often remain as dead code)
- [ ] No leftover temporary or debug tests (`temp` / `EXPERIMENT` / `Debug`)
- [ ] No touched file over about 250 lines (tests included; pre-existing files are fine as long as they did not grow)

## Reading the report

- [ ] Treat every "not handled, per spec" as a possible misreading of the purpose. Read a restriction as its purpose (e.g. do the work exactly once) and confirm it holds on every path (preview/export, single/split, cached/fresh). Settle it before committing; do not relay it as a caveat.
- [ ] Code it added without being asked and is asking about: decide it yourself and send approval or rejection in the next line.

## P1 checklist by type of change

- **Moving or deleting user files**: on failure, are the original and staged file destroyed? Is the kept copy in a durable location (not tmp)? Is there an automatic retry?
- **Protocol clients**: grep the server source and reference client to check event names, data shapes, and the flow after reconnecting.
- **Adding a field with a default**: does the value get dropped at call sites that rebuild the struct from an existing value?
- **Refactors**: compare where heavy work runs before and after (main thread vs queue, per event vs per save).
- **Chunked I/O**: does it reject or handle sizes that do not divide evenly (check against the reference implementation)?
- **Cross-platform**: diff vendored code against the original, and state explicitly which platform the host cannot verify.

## After review

- Send findings back to the same worker. A regression introduced in this PR is fixed with one more phase.
- If told "stop after the current work", review and stop.
- A second-opinion code review goes to codex review via `cliw run --review` (gpt-6.3-astra); a plan review goes to Hermes's own reviewer subagent. Do not add other outside CLIs on your own.
- Re-rate outside review findings before relaying them: check each against the Issues, open PRs and design docs, and reproduce it where cheap. Codex review rates unbuilt scope and race windows of a few milliseconds as P1/P2; report the corrected severity and whether a fix is worth it, not the raw label. Do not apply a blanket discount to a Codex label: rate each finding by when it happens, what the user does, and what breaks. A finding a user hits through normal UI use (wrong value sent, setting silently lost) keeps its P2.
