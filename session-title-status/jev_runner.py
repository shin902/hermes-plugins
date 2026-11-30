"""TypeSafe Jev status classifier, run as a Hermes ``no_agent`` cron script.

Per tick: pending sessions of cloud-allowed profiles only (monitor_script scope
``cloud``) -> ``inspect`` -> a deterministic rule or one Jev ``choice`` question ->
``set_status`` with that inspect's evidence_hash and checkpoint_token. Never calls
set_title.

Rules come first and never reach Jev, because the newest message already decides: a
``tool`` row, or an assistant row that still carries ``tool_calls``, is work in
progress (⏳); a ``user`` row or an empty transcript is an open request (🔴). Both
classifiers read that verdict from the plugin (``inspect`` returns ``rule_status``),
so the deterministic cases and the evidence are defined once, in ``__init__.py``.

Only a page ending on a final assistant response reaches Jev, which then sees just
that final exchange: the latest user message (head 2000 chars, the request) and the
assistant response (tail 6000 chars, where status cues like "please review" live),
with intermediate tool and planning rows dropped. The user message may be absent
from the window; that is normal and Jev judges the response alone. ``truncated`` says
a shown text was cut.

no_agent contract: stdout is delivered verbatim (empty = silent success), nonzero
exit is an error alert. Success prints one ``<profile>: N changed`` line per profile
with changed titles. Failures print ``JEV_ERROR <profile> <session> <class>`` lines
(no content, no key) to stderr and exit 1; other sessions still run. A failed
session gets no set_status, so it stays pending for the next tick.
``skipped``/``retry``/``checkpoint conflict`` results are normal and left for the
next tick.

Privacy: ``is_cloud_allowed`` (bot-acl ``local`` group, fail closed) selects the
sessions AND is re-checked immediately before every network send. Local-group
sessions are never sent to Jev, in dry-run too.

MIN_CONFIDENCE = 0.30. Jev confidence is how concentrated the probabilities are
(1 = one option, 0 = uniform). Below it the answer is not trusted and the status is
🔴, the existing "no clearer state can be established" meaning. Calibrated on 40
recent default/coding sessions (dry-run): confidence did not separate agreement
with the local model from disagreement (median 0.65 vs 0.60), so the threshold is
deliberately low and only catches near-uniform answers (roughly 7-10% of sessions
at 0.30; 0.50 would turn about a third red).

``--dry-run`` does everything except set_status: one JSON line per session with
``rule``/``chosen`` (a rule line has null ``jev_choice``, ``confidence`` and
``probabilities``). ``--recent N`` (dry-run only) classifies the N newest eligible
sessions regardless of checkpoint, for calibration; ``--profile`` (repeatable) limits
the profiles.
"""
import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

MIN_CONFIDENCE = 0.30
QUESTION_ID = 'status'
# Stable ASCII option keys -> status emoji.
OPTIONS = {'unresolved': '🔴', 'outbox': '📤', 'review': '👀', 'running': '⏳', 'done': '✅'}
QUESTION = {
    'type': 'choice',
    'instructions': (
        'Pick the single best status for this session from its final exchange: the latest user '
        'request and the assistant\'s final response to it. The user request is context and may '
        'be absent; then judge the assistant response alone. Long text is cut at the head '
        'of the request and the end of the response; "truncated" means that happened and the rest '
        'was not shown. The title is only a human label; a leading status emoji in it is not '
        'evidence. An assistant claiming completion does not override a pending check, an '
        'unanswered part of the user request, or an error. Choose running only when work is '
        'genuinely in progress, never for a promise, plan, acknowledgement or mere waiting. If no '
        'clearer state can be established, choose unresolved.'),
    'criteria': {
        'unresolved': 'A blocker, error or failure, an open user request that nobody has answered '
                      'yet, or ambiguous or insufficient evidence. Use only when no clearer state can '
                      'be established.',
        'outbox': 'The evidence explicitly shows a completed draft or message awaiting sending.',
        'review': 'The assistant reported or delivered a result, change or question, and the work now '
                  'awaits the user\'s validation, review, confirmation or next decision.',
        'running': 'Work is genuinely running or in progress right now, not a promise, plan, '
                   'acknowledgement or mere waiting.',
        'done': 'Explicitly complete: nothing newer is unresolved and no check is pending.',
    },
}


def _load_sibling(name):
    path = Path(__file__).resolve().with_name(name)
    spec = importlib.util.spec_from_file_location('session_title_status_' + path.stem, path)
    if spec is None or spec.loader is None:
        raise RuntimeError('Cannot load ' + name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


monitor = _load_sibling('monitor_script.py')
PLUGIN = monitor.PLUGIN
hermes_runtime = _load_sibling('hermes_runtime.py')
env_file = _load_sibling('env_file.py')
jev_client = _load_sibling('jev_client.py')
# Missing key, transport failure, malformed response, or a privacy refusal.
JevError = jev_client.JevError
post_jev = jev_client.post
MODEL = jev_client.MODEL


def _jev_key():
    """TYPESAFE_API_KEY from the environment, else parsed (never sourced) from <root>/.env."""
    return os.environ.get('TYPESAFE_API_KEY') or env_file.env_file_value(hermes_runtime.install_root() / '.env', 'TYPESAFE_API_KEY')


def human_title(title):
    """Title without its leading status emoji: the emoji is not evidence."""
    for emoji in PLUGIN.STATES:
        if title.startswith(emoji):
            return title[len(emoji):].lstrip()
    return title


def build_payload(state):
    return {'model': MODEL, 'state': state, 'questions': {QUESTION_ID: QUESTION}}


def parse_response(response):
    return jev_client.parse_choice(response, QUESTION_ID, OPTIONS)


def classify(state, transport):
    """(emoji, confidence, probabilities, jev_choice) for one Jev state."""
    choice, confidence, probabilities = parse_response(transport(build_payload(state)))
    emoji = OPTIONS[choice] if confidence >= MIN_CONFIDENCE else OPTIONS['unresolved']
    return emoji, confidence, probabilities, choice


def _candidates(scope_profiles, recent, now):
    """Pending cloud work, or (calibration) the N newest eligible sessions."""
    if recent is None:
        pending, _ = monitor.pending_work(plugin=PLUGIN, now=now, scope='cloud')
        return [s for s in pending if not scope_profiles or s['profile'] in scope_profiles]
    found = []
    for profile in scope_profiles or list(PLUGIN.PROFILES):
        if not PLUGIN.is_cloud_allowed(profile):
            continue
        try:
            sessions, _ = PLUGIN.collect_all_sessions(profile)
        except Exception as exc:
            raise monitor.MonitorError('rest_list') from exc
        found += sessions
    found.sort(key=lambda s: monitor._epoch_seconds(s.get('last_active')) or 0, reverse=True)
    return found[:recent]


def run(dry_run=False, recent=None, profiles=None, transport=None, now=None, out=None, err=None):
    out, err = out or sys.stdout, err or sys.stderr
    now = time.time() if now is None else now
    try:
        work = _candidates(profiles, recent, now)
    except monitor.MonitorError as exc:
        print('MONITOR_ERROR %s' % exc, file=err)
        return 2
    if not work:
        return 0
    if transport is None:
        key = _jev_key()
        if not key:
            print('JEV_ERROR - - KeyMissing', file=err)
            return 1
        transport = lambda payload: post_jev(payload, key)
    changed, failures = {}, []
    for item in work:
        profile, sid = item['profile'], item['id']
        try:
            seen = PLUGIN.perform({'operation': 'inspect', 'profile': profile, 'session_id': sid})
            if 'skipped' in seen:
                continue
            # Defense in depth: re-check the partition right before any network send.
            if not PLUGIN.is_cloud_allowed(profile):
                raise JevError('privacy refusal')
            # The newest row may already decide the status: no network at all then.
            rule = seen['rule_status'] is not None
            if rule:
                emoji, choice, confidence, probabilities = seen['rule_status'], None, None, None
            else:
                state = {'title': human_title(seen['title']), 'truncated': seen['truncated'],
                         'messages': seen['messages']}
                emoji, confidence, probabilities, choice = classify(state, transport)
            if dry_run:
                print(json.dumps({'profile': profile, 'session_id': sid, 'title': seen['title'],
                                  'chosen': emoji, 'rule': rule, 'jev_choice': choice,
                                  'confidence': confidence, 'probabilities': probabilities},
                                 ensure_ascii=False), file=out)
                continue
            result = PLUGIN.perform({'operation': 'set_status', 'profile': profile, 'session_id': sid,
                                     'expected_title': seen['title'], 'status': emoji,
                                     'evidence_hash': seen['evidence_hash'],
                                     'checkpoint_token': seen['checkpoint_token']})
            if result.get('acknowledged') and result.get('updated'):
                changed[profile] = changed.get(profile, 0) + 1
        except Exception as exc:
            failures.append((profile, sid, type(exc).__name__))
    for profile in sorted(changed):
        print('%s: %d changed' % (profile, changed[profile]), file=out)
    for profile, sid, name in failures:
        print('JEV_ERROR %s %s %s' % (profile, sid, name), file=err)
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Classify cloud-allowed sessions with Jev.')
    parser.add_argument('--dry-run', action='store_true', help='classify and print; never set_status')
    parser.add_argument('--recent', type=int, metavar='N',
                        help='calibration: N newest eligible sessions regardless of checkpoint (dry-run)')
    parser.add_argument('--profile', action='append', choices=list(PLUGIN.PROFILES),
                        help='limit to this profile (repeatable)')
    args = parser.parse_args(argv)
    if args.recent is not None and (args.recent < 1 or not args.dry_run):
        parser.error('--recent needs N >= 1 and --dry-run')
    try:
        return run(dry_run=args.dry_run, recent=args.recent, profiles=args.profile)
    except Exception:
        print('JEV_ERROR internal', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
