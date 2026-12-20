# agent-usage

Adds a cached line of CLI agent usage (5-hour and weekly windows) to main agent
turns. Registration starts an asynchronous refresh; turns use the result for five
minutes once ready. Stale data is returned while a refresh runs. Failed refreshes
clear the cache. Cron and child sessions receive no line.

The plugin runs `cliw usage --window all --json`. Set `AGENT_USAGE_CLIW` to
override its default executable, `/home/shi/.hermes/sandbox-tools/.local/bin/cliw`.
Each agent shows the windows it reports, e.g.
`claude 5h 14% (reset 1h30m) w 13% · agy-gemini w 100%⚠ (reset 1d20h)`.
Usage of at least 80% in either window is marked ⚠. The 5-hour window always shows
the time left to its reset; the weekly window shows it only when marked ⚠.
Missing or past reset times omit the parentheses. Agents with no window value are
omitted.
