# RSS monitor v3 — public plugin pipeline

No changes to Hermes core; no monkey patches; no added daemon.

1. One standard script-only cron invokes `hermes rss-collect` every 15 minutes. Each feed gets one original-URL request, no immediate retry/fallback/cache-buster. The collector records individual failed fetches in `cron/rss-monitor/<job>-health.json` and `logs/cron-rss/<job>.jsonl`.
2. Each existing monitor cron invokes `hermes rss-monitor --job-id <id>`; this ONLY prepares queued items, never fetches. Unpublished batches get a fresh attempt generation so standard cron's pre-agent hash snapshot cannot swallow a retry. After confirmed publication the output stays stable, suppressing future LLM calls while empty.
3. The Hermes agent researches/summarizes with its usual memory/session context, then calls `rss_publish(batch_id, summary)`. The tool checks public cron execution identity; the personal-context checkout is fixed in `delivery.json`.
4. The tool writes a `sending` fence, runs the checkout's own `scripts/rss_to_raw.py --root <root> --commit` with one article's metadata on stdin, and acknowledges only when the printed `<RAW_RSS_DIR>/YYYY-MM/rss-<hash>.md` exists. A failed save is rewound to `ready` with the fence cleared and the reason kept in `last_error`, and the tool returns `success=false`, so the next run prepares the same article again; the converter then sees the file it already wrote and skips it. A rejected commit does not block the acknowledgement: the file is on disk, the reason is kept in `last_commit_error`, and the converter's `git add -- <RAW_RSS_DIR>` sweeps leftovers into a later commit (the plugin commits a leftover itself when a save only skipped an existing file). Standard cron final-answer delivery is `local`, preventing duplicate chat output. Agent/state/config failures still use native `failure_deliver`.

## Important guarantees/limits

- `seen_ids` means ever collected/deduplicated, NOT read/delivered. Unread work is retained in `pending` or `current`; delivery has a separate receipt.
- Saving is idempotent: one normalized URL always maps to the same file name and an existing file is never rewritten. A failed save therefore leaves no ambiguous state — the batch stays `ready` and is retried quietly on the next run. There is no quarantine, no failure counter and no manual step; a lasting failure surfaces only through the regular `success=false` tool result and the native cron failure lane. State written by older versions (`sending` or `unknown`) is normalised to `ready` on the next preparation.
- The archive directory inside the checkout is `RAW_RSS_DIR` in `settings.py` (currently `raw/rss`); change it only there, together with the checkout's `scripts/rss_to_raw.py`.
- An existing `<RAW_RSS_DIR>/YYYY-MM/rss-<hash>.md` file IS the save receipt; its commit is not part of that receipt. A path outside that shape, a failure notification, or a completed cron run are NOT receipts.
- Transient 404/500/timeouts are failed in plugin health/HTTP diagnostics but quiet in chat. The collector cron's success means it performed and recorded collection attempts, not that every feed succeeded. Per-feed HTTP status is no longer the per-feed native execution status; dispatcher executions only describe preparing/summarizing/publishing.
- Continuous outage records ONE notification ATTEMPT after three hours. Articles no longer use a chat transport and neither do outage notices: the attempt is stored as `unknown` in plugin health and the collector exits non-zero so the native failure lane reports it. It is not guaranteed delivery and is never repeated automatically. A successful fetch resets that feed's outage without a recovery message.
- Parse/config/state/summary/delivery errors are not treated as ordinary transient fetch failures. A changed nonce retries an agent that never publishes; an agent that falsely reports success cannot discard unread work.
- Legacy unverifiable prior articles stay quarantined in existing legacy fields and backup files, not acknowledged or automatically reposted.

## Configuration and profile

Link the canonical plugin into `$HERMES_HOME/plugins/rss-monitor/`. Configuration lives outside that shared source link, in `$HERMES_HOME/plugin-config/rss-monitor/`: `feeds.json` (job ID to original URL), `delivery.json` (same job IDs to `personal-context:<absolute checkout path>`, the save sink), and optional `policies.json`. `get_hermes_home()` scopes both configuration and durable state; subprocess `HERMES_HOME` is explicitly pinned. Move existing per-profile configs into that profile's configuration directory before switching deployments; never combine them. Enable only in the intended profile, using `hermes plugins enable rss-monitor`.

Every job processes exactly one article per run. Remaining articles stay pending;
retries retain the same article until delivery is confirmed. Batch size is not configurable.
Collection, preparation and publication use the current Hermes profile only;
explicit home selection and the legacy `run_monitor(home, ...)` entry point are no longer supported.
This removes an API feature; it does not add filesystem or process isolation.

Do not let the model edit state or split saving and reading operations. Generic send_message tools are not an alternative to the dedicated publish tool. Keep standard cron automatic delivery local.

## Shorts policy

`policies.json` enables `exclude_youtube_shorts` only for the AI整体師 job. Preparation deterministically removes YouTube URLs whose parsed path starts with `/shorts/` from pending/ready batches; titles, descriptions and hashtags do not affect classification, records policy exclusions separately from delivery, and emits stable empty output when nothing remains. Mixed batches retain normal videos; modified ready batches get a new ID to reject stale publishers. In-flight or legacy `sending`/`unknown` batches are normalised and retried, never discarded. Publication independently rejects an unfiltered Shorts batch. Other jobs retain their existing behavior. This does not guess Shorts from video duration; unmarked watch URLs cannot be classified by this filter alone.

## Verification

- `python test_runtime.py`: isolated state, retry-after-failure (fence cleared, same batch, fresh nonce), repeated failures never stalling, idempotent re-save, legacy `sending`/`unknown` normalisation, save-path validation, current-cron ownership and fixed targets, stable empty output, single-attempt/outage policy, diagnostics redaction, plus a throwaway personal-context checkout (git init + copied `rss_to_raw.py`) proving the real save, idempotent re-run, acknowledgement of a rejected commit, and the leftover commit on the next save.
- Live verification must separately execute actual collector/dispatcher jobs and read back their native execution ledger, plugin state and the saved file in the checkout. A no_change run does not prove an article was saved.
