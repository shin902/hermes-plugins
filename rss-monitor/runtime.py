"""RSS-owned durable state. Native cron only schedules, monitors and runs the agent."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import NamedTuple
import uuid

from .atomic_json import write_json as write
from .settings import RAW_RSS_DIR, config_dir, home as current_home
from .monitor import EMPTY_OUTPUT, MAX_OUTPUT_CHARS, TransientFetchError, fetch_feed

# Absolute interpreter path; the sink script is standard-library only.
PYTHON = sys.executable if os.path.isabs(sys.executable or '') else '/usr/bin/python3'
SINK = re.compile(r'personal-context:(/\S+)')
SAVED_PATH = re.compile(re.escape(RAW_RSS_DIR) + r'/\d{4}-\d{2}/rss-[0-9a-f]{12}\.md')
# Fields written while a save is in flight; cleared as soon as the batch is retryable.
FENCE_FIELDS = ('execution_id', 'target', 'summary_hash', 'message_ids', 'sending_started_at')


@contextmanager
def locked(job_id: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', job_id):
        raise ValueError('Invalid job ID')
    directory = current_home() / 'cron/rss-monitor'
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / f'{job_id}.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield directory / f'{job_id}.json'


def read(path: Path, url: str | None = None) -> dict:
    state = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(state, dict) or state.get('version') != 3
            or not isinstance(state.get('seen_ids'), list)
            or not isinstance(state.get('pending'), list)
            or not isinstance(state.get('output'), str)
            or not isinstance(state.get('monitor_generation'), int)
            or (url is not None and state.get('url') != url)):
        raise ValueError('Invalid RSS state; migration required, refusing to consume articles')
    current = state.get('current')
    # 'sending' marks a save in flight and 'unknown' only survives from older state files;
    # prepare() normalises both back to 'ready' because saving is idempotent.
    if current is not None and (not isinstance(current, dict) or not current.get('batch_id')
            or current.get('status') not in {'ready', 'sending', 'unknown'}
            or not isinstance(current.get('items'), list) or not current['items']):
        raise ValueError('Invalid RSS current batch')
    if (state['monitor_generation'] < 0 or isinstance(state['monitor_generation'], bool)
            or any(not isinstance(i, str) or not i for i in state['seen_ids'])):
        raise ValueError('Invalid RSS IDs/generation')
    def validate_items(items):
        for item in items:
            if (not isinstance(item, dict) or any(not isinstance(item.get(k), str)
                    for k in ('id', 'url', 'title', 'published', 'description'))
                    or not item['id'] or not re.match(r'^https?://', item['url'])):
                raise ValueError('Invalid RSS article fields')
        if len({i['id'] for i in items}) != len(items):
            raise ValueError('Duplicate RSS article IDs')
    validate_items(state['pending'])
    if current:
        if not re.fullmatch(r'[a-f0-9]{32}', current['batch_id']):
            raise ValueError('Invalid RSS batch ID')
        validate_items(current['items'])
        if {i['id'] for i in current['items']} & {i['id'] for i in state['pending']}:
            raise ValueError('RSS article appears in both current and pending')
    last = state.get('last_delivery')
    if last is not None and (not isinstance(last, dict) or last.get('status') != 'delivered'
            or not isinstance(last.get('message_ids'), list) or not last['message_ids']
            or any(not isinstance(i, str) or not i.strip() for i in last['message_ids'])):
        raise ValueError('Invalid RSS delivery receipt')
    return state


def reset_batch(current: dict, error: str | None = None) -> None:
    """Make a batch retryable again; the same URL always maps to the same file."""
    for key in FENCE_FIELDS + ('delivery_error',):
        current.pop(key, None)
    current['status'] = 'ready'
    if error is not None:
        current['last_error'] = error[:1000]


def initial(url: str, items: list[dict]) -> dict:
    return {'version': 3, 'url': url, 'seen_ids': sorted({i['id'] for i in items}),
            'pending': [], 'current': None, 'monitor_generation': 0, 'output': EMPTY_OUTPUT}


def collect(job_id: str, url: str, *, now: float | None = None) -> dict:
    at = time.time() if now is None else now
    with locked(job_id) as path:
        state = read(path, url) if path.exists() else None
        try:
            items = fetch_feed(url, diagnostics_path=current_home() / 'logs/cron-rss' / f'{job_id}.jsonl')
        except TransientFetchError as exc:
            health_path = path.with_name(f'{job_id}-health.json')
            health = json.loads(health_path.read_text()) if health_path.exists() else {}
            outage = health.get('outage') or {'first_failure_at': at, 'failures': 0, 'alert_attempted': False}
            alert = not outage['alert_attempted'] and at - outage['first_failure_at'] >= 10800
            outage.update(failures=outage['failures'] + 1, last_failure_at=at,
                          alert_attempted=outage['alert_attempted'] or alert)
            health.update(status='fetch_failed', error=str(exc), outage=outage, at=at)
            write(health_path, health)
            return {'ok': False, 'transient': True, 'alert': alert, 'error': str(exc)}
        if state is None:
            state = initial(url, items)
        else:
            seen = set(state['seen_ids'])
            state['pending'].extend(reversed([i for i in items if i['id'] not in seen]))
            state['seen_ids'] = sorted(seen | {i['id'] for i in items})
        write(path, state)
        write(path.with_name(f'{job_id}-health.json'), {'status': 'ok', 'at': at})
        return {'ok': True, 'pending': len(state['pending'])}


def excludes_shorts(job_id: str) -> bool:
    path = config_dir() / 'policies.json'
    policies = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    return policies.get(job_id, {}).get('exclude_youtube_shorts') is True


def is_short(item: dict) -> bool:
    from urllib.parse import urlsplit
    url = urlsplit(item['url'])
    host = (url.hostname or '').lower()
    youtube = host == 'youtube.com' or host.endswith('.youtube.com')
    return youtube and url.path.startswith('/shorts/')


def filter_shorts(state: dict) -> bool:
    """Record policy exclusions, never pretend they are delivery receipts."""
    current = state['current']
    excluded = [i for i in state['pending'] if is_short(i)]
    if current:
        excluded.extend(i for i in current['items'] if is_short(i))
    if not excluded:
        # Delivered snapshots are cached to suppress retries. Clear a Shorts-only
        # snapshot once on policy activation so it cannot be fed to the agent again.
        if not current and not state['pending']:
            cached = json.loads(state['output']).get('items', [])
            if cached and all(is_short(item) for item in cached):
                state['output'] = EMPTY_OUTPUT
                return True
        return False
    state['pending'] = [i for i in state['pending'] if not is_short(i)]
    if current:
        remaining = [i for i in current['items'] if not is_short(i)]
        # Invalidate any previously prepared mixed batch; stale publishers fail closed.
        state['current'] = ({'batch_id': uuid.uuid4().hex, 'status': 'ready', 'items': remaining}
                            if remaining else None)
    records = state.setdefault('policy_exclusions', {})
    for item in excluded:
        records[item['id']] = {'reason': 'youtube_shorts', 'url': item['url']}
    if not state['current'] and not state['pending']:
        state['output'] = EMPTY_OUTPUT
    return True


def prepare(job_id: str) -> str:
    """Nonce only unacknowledged batches: native pre-agent snapshots cannot lose a retry."""
    with locked(job_id) as path:
        state = read(path)
        if state['current'] and state['current']['status'] != 'ready':
            reset_batch(state['current'])
        if excludes_shorts(job_id) and filter_shorts(state):
            write(path, state)
        current = state['current']
        if current and len(current['items']) > 1:
            state['pending'] = current['items'] + state['pending']
            state['current'] = current = None
        if not current and state['pending']:
            batch = state['pending'][:1]
            if len(json.dumps({'items': batch}, ensure_ascii=False)) > MAX_OUTPUT_CHARS - 300:
                raise ValueError('Article exceeds RSS context limit')
            state['pending'].pop(0)
            current = {'batch_id': uuid.uuid4().hex, 'status': 'ready', 'items': batch}
            state['current'] = current
        if current:
            state['monitor_generation'] += 1
            state['output'] = json.dumps({'batch_id': current['batch_id'],
                'attempt': state['monitor_generation'], 'items': current['items']},
                ensure_ascii=False, separators=(',', ':'))
            write(path, state)
        return state['output']


def job_name(job_id: str) -> str:
    """Cron job name used for attribution; empty when jobs.json is unreadable."""
    try:
        jobs = json.loads((current_home() / 'cron/jobs.json').read_text(encoding='utf-8'))['jobs']
    except (OSError, ValueError, KeyError, TypeError):
        return ''
    for job in jobs if isinstance(jobs, list) else []:
        if isinstance(job, dict) and job.get('id') == job_id and isinstance(job.get('name'), str):
            return job['name'].strip()
    return ''


def sink_root(target: str) -> Path:
    """Absolute personal-context checkout named by a delivery target."""
    match = SINK.fullmatch(target or '')
    if not match:
        raise ValueError('RSS delivery target must be personal-context:<absolute path>')
    return Path(match.group(1))


def excerpt(description: str, limit: int = 300) -> str:
    text = ' '.join(description.split())
    return text if len(text) <= limit else text[:limit] + '…'


class Saved(NamedTuple):
    path: str
    commit_error: str | None = None


def commit_detail(result) -> str:
    text = (result.stderr or result.stdout).strip()
    for line in text.splitlines():
        if 'commit できません' in line:
            return line.strip()[:1000]
    return text[:1000] or 'git commit failed'


def commit_saved(root: Path) -> str | None:
    """Commit RAW_RSS_DIR leftovers; the converter only commits when it creates a file."""
    base = ['git', '-c', f'safe.directory={root}', '-C', str(root)]
    try:
        dirty = subprocess.run(base + ['status', '--porcelain', '--', RAW_RSS_DIR],
                               capture_output=True, text=True)
        if dirty.returncode != 0 or not dirty.stdout.strip():
            return None
        for command in (['add', '--', RAW_RSS_DIR],
                        ['commit', '-m', 'rss: add saved articles', '--', RAW_RSS_DIR]):
            result = subprocess.run(base + command, capture_output=True, text=True)
            if result.returncode != 0:
                return (result.stderr or result.stdout).strip()[:1000] or 'git commit failed'
    except OSError as exc:
        return str(exc)[:1000]
    return None


def archive(target: str, entry: dict) -> Saved:
    """Save one article through the checkout's own converter.

    The saved file is the receipt. A commit failure is reported, never fatal: the file is
    already on disk and the converter's `git add -- RAW_RSS_DIR` sweeps leftovers next time it
    creates an article.
    """
    root = sink_root(target)
    script = root / 'scripts/rss_to_raw.py'
    if not script.is_file():
        raise ValueError(f'RSS archive sink is not a personal-context checkout: {root}')
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8',
           'HERMES_HOME': str(current_home())}
    for key in ('HOME', 'USER'):
        if os.environ.get(key):
            env[key] = os.environ[key]
    result = subprocess.run([PYTHON, str(script), '--root', str(root), '--commit'],
                            input=json.dumps(entry, ensure_ascii=False), text=True,
                            capture_output=True, env=env, cwd=str(root), timeout=120)
    lines = result.stdout.splitlines()
    created = any(line.lstrip().startswith('作成 ') for line in lines)
    for line in lines:
        match = SAVED_PATH.search(line)
        if match and (root / match.group()).is_file():
            if created:
                return Saved(match.group(),
                             None if result.returncode == 0 else commit_detail(result))
            # Nothing was written, so the converter never attempted its commit.
            return Saved(match.group(), commit_saved(root))
    raise RuntimeError('Article not saved: '
                       + ((result.stderr or result.stdout).strip()[:1000] or 'no output'))


def publish(job_id: str, execution_id: str, batch_id: str, text: str,
            target: str, *, saver=archive) -> dict:
    """LLM selects summary; code alone archives/ACKs. A failed save stays retryable."""
    if not execution_id:
        raise ValueError('RSS publish requires an owned cron execution')
    sink_root(target)  # Reject anything but the fixed personal-context destination.
    if not isinstance(text, str) or not 30 <= len(text.strip()) <= 8000:
        raise ValueError('Invalid summary size')
    if re.search(r'MEDIA:|\[\[as_document\]\]|@everyone|@here|<@', text, re.I):
        raise ValueError('RSS publish is text-only; media/mention directives are forbidden')
    with locked(job_id) as path:
        state = read(path)
        last = state.get('last_delivery')
        if last and last['batch_id'] == batch_id:
            return {'success': True, 'already_delivered': True, 'message_ids': last['message_ids']}
        current = state['current']
        if (not current or current['batch_id'] != batch_id or current['status'] != 'ready'
                or len(current['items']) != 1):
            raise ValueError('Batch not ready or wrong batch ID; refusing to resend')
        item = current['items'][0]
        if excludes_shorts(job_id) and is_short(item):
            raise ValueError('YouTube Shorts publication is disabled for this job')
        if item['url'] not in text:
            raise ValueError('Summary must include every original item URL')
        name = job_name(job_id)
        entry = {'url': item['url'],
                 'feed': f'{name} ({state["url"]})' if name else state['url'],
                 'title': item['title'], 'published': item['published'],
                 'excerpt': excerpt(item['description']), 'summary': text,
                 'summary_by': f'hermes cron {job_id} ({name})' if name else f'hermes cron {job_id}'}
        current.update(status='sending', execution_id=execution_id, target=target,
                       summary_hash=hashlib.sha256(text.encode()).hexdigest(), message_ids=[],
                       sending_started_at=time.time())
        write(path, state)  # Before the archive side effect; survives SIGKILL.
        try:
            saved, commit_error = saver(target, entry)
            if (not isinstance(saved, str) or not SAVED_PATH.fullmatch(saved)
                    or not (sink_root(target) / saved).is_file()):
                raise RuntimeError(f'Article save not confirmed: {saved!r}')
            current['message_ids'] = [saved]
            current.pop('last_error', None)
            write(path, state)
        except Exception as exc:
            reset_batch(current, str(exc) or type(exc).__name__)
            write(path, state)
            raise
        if commit_error:
            state['last_commit_error'] = commit_error
        else:
            state.pop('last_commit_error', None)
        state['last_delivery'] = {**current, 'status': 'delivered', 'delivered_at': time.time()}
        state['current'] = None
        write(path, state)
        return {'success': True, 'batch_id': batch_id, 'message_ids': current['message_ids']}
