# Splitting and phasing

## Splitting

- One task per independent concern. A single cross-cutting change (a storage-format migration, etc.) stays one task; if you split it, workers compile against each other's half-written interfaces.
- If several features need the same new core API, split it out as a small leading task. After it is merged, start the dependent tasks from the updated branch. Their spec names the API by signature: "read it, do not change it".
- Fix the editable files per task. If a shared file is unavoidable, also fix the owning functions and areas by name. First check whether one side can be mounted on a different host so the sharing goes away.
- Steps that truly need a shared file come in a later phase, after the other task merges.
- When parallel tasks talk to each other, write the interface contract (URL, port, JSON, error shape, Origin) into both specs in identical wording.
- With a cheap, slow model, split into small pieces and run many in parallel. A test-only task alongside the feature tasks is fine.
- Tasks that add tests to the end of the same test file almost always conflict. Specify where tests go.

## Code that races, aborts or restarts

- Before writing the spec for a part that runs concurrently, can be stopped midway, or restarts, and that loses or duplicates something when it breaks, load the `model-checking` skill (if installed) and check the design. Put its rules and every reproduced failing order into the spec's acceptance as ordinary tests. After the implementation passes review, check the real code the same way.

## Phases

- Each phase can be verified on its own. Example: pure types + unit tests → storage layer → app wiring → docs.
- Do not hand over several phases at once. "Stop after this phase and report."
- When the scope changes (core → integration → UI), start a new worker session. Reuse a session only for follow-ups to the same task.
- When a phase is unrelated to the long conversation before it, start a new session (long context makes it fail).
- Large new modules: write the file split (about 250 lines or less per file) into the spec in advance.

## Device, network, external services

- Require a boundary that can be swapped for fakes, and state "tests do not use the real device or real server".
- For UI tests, name a launch argument that swaps in the fakes.
- Hardware: enumerate it read-only first and put the table into the spec. Phase 1 is read-only; the worker only builds the probe. Run it and write to the device only after confirming with the user.

## Requirement notes

- When requirements come from notes, take the last word on each point. Write cancelled items into the spec as "do not build".
- A different problem found during the investigation gets its own separate task.
