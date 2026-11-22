"""Register the orchestration skills only.

orchestration: the workflow for handing work to subagents and CLI agents.
cli-workers: the cliw commands for Claude Code and dsh workers.
This plugin provides no tools, hooks or commands.
"""

from pathlib import Path

SKILLS = {
    "orchestration": "Use when handing work to subagents or CLI agents.",
    "cli-workers": "Use when handing a task to Claude Code or dsh via cliw.",
}


def register(ctx):
    root = Path(__file__).resolve().parent / "skills"
    for name, description in SKILLS.items():
        ctx.register_skill(name, root / name / "SKILL.md", description)
