# Setup (Claude Code, dsh)

## Claude Code

1. Install with a pinned version: `npm i -g @anthropic-ai/claude-code@<ver>`.
2. Log in by URL: `claude auth login --claudeai` prints a
   `claude.com/cai/oauth/authorize` URL; the user approves it in a browser and
   pastes the code at `Paste code here`. Prefer this to `setup-token`. Set
   `CLAUDE_CONFIG_DIR` to keep this login separate from another one on the
   same machine.
3. Verify: `claude auth status` → `loggedIn: true`. Launch workers with the
   same `CLAUDE_CONFIG_DIR`.

## dsh (DeepSeek Harness + Command Code)

- Upgrade `@deepseek-ai/dsh` and `@deepseek-harness-tui/dsh-tui` together: the
  TUI's peer list pins exact `@deepseek-ai/dsh-cmdline` versions. Check
  `npm view @deepseek-harness-tui/dsh-tui@<v> peerDependencies` and
  `npm view @deepseek-ai/dsh dist-tags` (the matching build is often on `next`).
- `dsh-commandcode-provider` must appear in both
  `dsh --profile headless --dump-config` and `--profile dsh-tui --dump-config`.
- Key: `COMMANDCODE_API_KEY` in `$DSH_HOME/.env`, `chmod 600`; load it with
  `set -a; . "$DSH_HOME/.env"; set +a`.
- The TUI needs `COMMANDCODE_MODELS_TIMEOUT_MS=1`; otherwise the first request
  races the catalog fetch and fails with `UNKNOWN_MODEL`.
- Smoke test: `timeout 120 dsh --profile headless "Reply with exactly: PONG"`.
  `PONG` + exit 0 = working.
- Harmless: `--dump-config` warnings about disabling `tool-ralph` /
  `tool-subagent-list-agents`; `pnpm peers check` complaints.

## Credentials

- Never read, print or log key/token values. Check presence with a local
  deterministic command (`test -s`, `grep -c '^KEY='`, `claude auth status`)
  and report booleans only.
- For the user to store a key, give editor steps (open file, one line
  `KEY=value`, `chmod 600`), not a ready-made `printf` one-liner: placeholders
  and `%s` get redacted in chat, so the pasted command silently writes nothing.
- Setup is done only after a real model round-trip (the PONG test);
  `MISSING_CREDENTIAL` means the key is absent, not a broken install.
