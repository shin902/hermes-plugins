"""Register the orchestration skill only.

The workflow for handing work to subagents and CLI agents. CLI command
details stay in the cli-agent-workers skill. This plugin provides no tools,
hooks or commands.
"""

from pathlib import Path

SKILLS = {
    "orchestration": "Use when handing work to subagents or CLI agents.",
}


def register(ctx):
    root = Path(__file__).resolve().parent / "skills"
    for name, description in SKILLS.items():
        ctx.register_skill(name, root / name / "SKILL.md", description)
