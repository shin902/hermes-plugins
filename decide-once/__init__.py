"""Register the decide-once skills only.

The user's attention is spent once, at the start: settle the request in a few
rounds of questions, agree on one plan, then run to the end without further
check-ins. This plugin provides no tools, hooks or commands.
"""

from pathlib import Path

SKILLS = {
    "grilling": "Use when settling a request before work. Ask in rounds.",
    "pipeline": "Use for larger build requests. Grill, plan, agree, run.",
}


def register(ctx):
    root = Path(__file__).resolve().parent / "skills"
    for name, description in SKILLS.items():
        ctx.register_skill(name, root / name / "SKILL.md", description)
