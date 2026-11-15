# decide-once

Skill-only Hermes plugin for lowering the cognitive load of working with an
agent. The user decides once, at the start: the agent settles the request in a
few rounds of questions, shows one plan the user can read on a single screen,
and after the user's OK runs to the end without further check-ins.

| Skill | Use |
| --- | --- |
| `decide-once:grilling` | Before work: ask only what the user alone can decide, in rounds of up to five questions, each with a recommended answer. Technical choices are made by the agent and recorded as `D-xx`. |
| `decide-once:pipeline` | Larger build requests: grilling, an agent-facing plan, a one-screen summary, one agreement, then uninterrupted execution, verification and a report. |

Not for small fixes, lookups or early prototypes.

The plugin registers no tools, hooks, commands or network access.

## Enable

```sh
ln -s /home/shi/ghq/github.com/shin902/hermes-plugins/decide-once ~/.hermes/plugins/decide-once
hermes plugins enable decide-once
```

Skills appear in the next session.

## Test

```sh
PYTHONPATH=~/.hermes/hermes-agent python3 -m unittest decide-once/test_plugin.py
```
