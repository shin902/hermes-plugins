"""Register the orchestration skills and the hook that blocks foreground sleeps.

orchestration: the workflow for handing work to CLI agents (subagents only outside development).
cli-workers: the cliw commands for Claude Code and dsh workers.
This plugin provides no tools or commands.
"""

from pathlib import Path

from .no_sleep import pre_tool_call

SKILLS = {
    "orchestration": "Use when delegating work. Dev goes to CLI workers only.",
    "cli-workers": "Use when handing a task to a CLI agent via cliw.",
}


def register(ctx):
    root = Path(__file__).resolve().parent / "skills"
    for name, description in SKILLS.items():
        ctx.register_skill(name, root / name / "SKILL.md", description)
    ctx.register_hook("pre_tool_call", pre_tool_call)
