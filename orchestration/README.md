# orchestration

Skill-only Hermes plugin with the workflow for handing work to subagents
(`delegate_task`) and CLI agents (Claude Code, dsh): split the work, write a
TASK.md spec, dispatch, monitor, review, commit each passing round, and clean
up.

| Skill | Use |
| --- | --- |
| `orchestration:orchestration` | Any time work is too heavy for the main model and goes to a subagent or a CLI worker. |
| `orchestration:cli-workers` | The `cliw` commands for handing a task to Claude Code or dsh, plus their setup. |

`orchestration` is authoritative for the workflow; `cli-workers` holds only the
commands. Install paths for a given machine belong in a local skill.

The plugin registers no tools, hooks, commands or network access.

## Enable

```sh
ln -s /home/shi/ghq/github.com/shin902/hermes-plugins/orchestration ~/.hermes/plugins/orchestration
hermes plugins enable orchestration
```

The enable output says where the skill is live. Without a `Live in open chats`
line, restart the Desktop / dashboard backend.

## Test

```sh
PYTHONPATH=~/.hermes/hermes-agent python3 -m unittest orchestration/test_plugin.py
```
