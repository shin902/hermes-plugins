# agent-usage

Adds a cached line of CLI agent 5-hour usage to main agent turns. Registration
starts an asynchronous refresh; turns use the result for five minutes once ready.
Stale data is returned while a refresh runs. Failed refreshes clear the cache.
Cron and child sessions receive no line.

The plugin runs `cliw usage --window 5h --json`. Set `AGENT_USAGE_CLIW` to
override its default executable, `/home/shi/.hermes/sandbox-tools/.local/bin/cliw`.
Agents without a 5-hour value are omitted; usage of at least 80% is marked ⚠.
