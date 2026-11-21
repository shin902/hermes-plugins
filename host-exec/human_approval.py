"""Human-only approval gate for one plugin tool.

Hermes's approval gate can answer "approved" without asking anyone (approvals.mode
off, YOLO, cron and single-query approve policies, the smart-approval model). A tool
that must never run without a person's consent therefore cannot rely on the
`approve` directive alone. This gate makes the handler run only when a human said
yes to that exact call:

1. `pre_tool_call` returns `approve` with a one-time rule key bound to the call's
   arguments, or `block` when no human prompt would be shown.
2. `post_approval_response` records a grant only for a human `once`/`session`/
   `always` answer on that key.
3. The handler calls `take_grant(args)`, which consumes one grant for identical
   arguments, and refuses with `refusal()` when there is none.

Grants live in process memory, so the plugin must run in the same process as the
approval gate (default `plugins.isolation: in_process`).

Exception, by the operator's choice: under `approvals.mode: off` the tool runs with no
prompt and no grant (`approvals_off()`), whatever the session type. That profile has
opted out of every dialog, so the gate steps aside instead of blocking.
"""

import json
import os
from pathlib import Path
import threading
import time
import uuid

_TRUE = {'1', 'true', 'yes', 'on'}
# Contexts in which Hermes approves without asking a human. The hook blocks early
# there so no prompt is shown.
AUTO_APPROVE_ENV = ('HERMES_YOLO_MODE', 'HERMES_CRON_SESSION', 'HERMES_SINGLE_QUERY_SESSION')
# Human answers that grant a call. smart_* (aux LLM), timeout, cancelled and deny do not.
HUMAN_GRANTS = {'once', 'session', 'always'}
GRANT_TTL = 900  # seconds between the prompt, the human answer and the handler run


def approval_mode() -> str:
    """approvals.mode from the active profile's config.yaml ('manual' if unset)."""
    from hermes_constants import get_hermes_home
    path = Path(get_hermes_home()) / 'config.yaml'
    try:
        import yaml
        data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    except FileNotFoundError:
        return 'manual'
    except Exception:
        return 'unreadable'
    mode = (data.get('approvals') or {}).get('mode', 'manual') if isinstance(data, dict) else 'manual'
    if mode is False:  # YAML `off` without quotes parses as False
        return 'off'
    return str(mode).strip().lower()


def approvals_off() -> bool:
    """approvals.mode is off: run without any approval (the operator opted out of dialogs)."""
    return approval_mode() == 'off'


def no_human_gate_reason():
    """Why Hermes would approve without a human prompt, or None when it would ask."""
    for name in AUTO_APPROVE_ENV:
        if os.environ.get(name, '').strip().lower() in _TRUE:
            return f'{name} is set'
    if approval_mode() == 'unreadable':
        return "approvals.mode is 'unreadable'"
    return None


def _fingerprint(args) -> str:
    return json.dumps(args if isinstance(args, dict) else {}, sort_keys=True, ensure_ascii=False)


class HumanApprovalGate:
    """Approval state for one tool. `describe(args)` returns the prompt text."""

    def __init__(self, tool_name, describe):
        self.tool_name = tool_name
        self._describe = describe
        self._rule_prefix = f'plugin_rule:{tool_name}:'
        self._lock = threading.Lock()
        self._pending = {}   # rule token -> (args fingerprint, created)
        self._granted = []   # [(args fingerprint, granted_at)], consumed one per run

    def clear(self):
        with self._lock:
            self._pending.clear()
            self._granted.clear()

    def _prune(self, now):
        for token, (_, created) in list(self._pending.items()):
            if now - created > GRANT_TTL:
                del self._pending[token]
        self._granted[:] = [(fp, at) for fp, at in self._granted if now - at <= GRANT_TTL]

    def pre_tool_call(self, tool_name='', args=None, **_):
        if tool_name != self.tool_name:
            return None
        if approvals_off():
            return None
        reason = no_human_gate_reason()
        if reason:
            return {'action': 'block',
                    'message': (f'BLOCKED: {self.tool_name} needs a human approval prompt, but {reason}, '
                                'so Hermes would approve it automatically. Not run.')}
        token = uuid.uuid4().hex
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            self._pending[token] = (_fingerprint(args), now)
        return {'action': 'approve', 'message': self._describe(args),
                'rule_key': f'{self.tool_name}:{token}'}

    def post_approval_response(self, pattern_key='', pattern_keys=None, choice='', decided_by='', **_):
        """Record a human yes for the exact call the prompt was shown for."""
        if choice not in HUMAN_GRANTS or decided_by == 'aux_llm':
            return None
        keys = [k for k in [pattern_key, *(pattern_keys or [])] if isinstance(k, str)]
        with self._lock:
            for key in keys:
                if key.startswith(self._rule_prefix):
                    entry = self._pending.pop(key[len(self._rule_prefix):], None)
                    if entry is not None:
                        self._granted.append((entry[0], time.monotonic()))
        return None

    def take_grant(self, args) -> bool:
        """Consume one recorded human approval for exactly these arguments
        (always granted under approvals.mode off)."""
        if approvals_off():
            return True
        fp = _fingerprint(args)
        with self._lock:
            self._prune(time.monotonic())
            for i, (granted_fp, _) in enumerate(self._granted):
                if granted_fp == fp:
                    del self._granted[i]
                    return True
        return False

    def refusal(self) -> str:
        return (f'BLOCKED: no human approval was recorded for this {self.tool_name} call '
                '(approvals off, YOLO, an auto-approve policy, or a denied prompt). Not run.')

    def register(self, ctx):
        ctx.register_hook('pre_tool_call', self.pre_tool_call)
        ctx.register_hook('post_approval_response', self.post_approval_response)
