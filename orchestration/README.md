# orchestration

Hermes plugin with the workflow for handing work to CLI agents
(Claude Code, dsh, agy via `cliw`). Development never goes to Hermes subagents
(`delegate_task`); they are kept for non-development work that needs the Hermes
harness. Split the work, write a
TASK.md spec, dispatch, monitor, review, commit each passing round, and clean
up.

| Skill | Use |
| --- | --- |
| `orchestration:orchestration` | Any time work is too heavy for the main model. Development goes to a CLI worker only. |
| `orchestration:cli-workers` | The `cliw` commands for handing a task to a CLI agent (Claude Code, dsh, agy, codex, opencode), `cliw usage`, plus setup. |

`orchestration` is authoritative for the workflow; `cli-workers` holds only the
commands. Install paths for a given machine belong in a local skill.

The `pre_tool_call` hook blocks sleeps of one second or more in a foreground
`terminal` command or in `execute_code`: they freeze the chat. The agent is told
to run the command in the background and wait for the completion notice.

The plugin registers no tools, commands or network access.

## Enable

```sh
ln -s ~/ghq/github.com/shin902/hermes-plugins/orchestration ~/.hermes/plugins/orchestration
hermes plugins enable orchestration
```

The enable output says where the skill is live. Without a `Live in open chats`
line, restart the Desktop / dashboard backend.

## Test

```sh
PYTHONPATH=~/.hermes/hermes-agent python3 -m unittest orchestration/test_plugin.py
```
