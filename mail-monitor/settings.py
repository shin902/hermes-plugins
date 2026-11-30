"""Profile-local mail-monitor configuration."""

import json
from pathlib import Path

from .hermes_runtime import profile_home


def home():
    return profile_home()


def settings():
    return json.loads((Path(__file__).parent/'settings.json').read_text())
