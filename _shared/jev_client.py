"""TypeSafe Jev transport and `choice` answer validation.

Source: `_shared/jev_client.py`. The file of this name inside a plugin is a copy written
by `_shared/sync.py`; edit the source and run that script, never the copy. Callers own the question, the thresholds and the key
lookup; this module owns the endpoint, the size limits and the response contract.
"""

import json
import math
import urllib.error
import urllib.request

API_URL = 'https://api.typesafe.ai/v1/systemone'
MODEL = 'jev-latest'
MAX_REQUEST_BYTES = 32 * 1024 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
TIMEOUT = 30


class JevError(ValueError):
    """Transport failure or a response outside the documented contract.

    The message never carries the key, the request or the response body."""


def post(payload, key):
    """POST one request and return the decoded JSON response."""
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(body) > MAX_REQUEST_BYTES:
        raise JevError('request too large')
    request = urllib.request.Request(API_URL, data=body, method='POST', headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise JevError('response too large')
        return json.loads(raw)
    except JevError:
        raise
    except urllib.error.HTTPError as exc:
        raise JevError('HTTP %d' % exc.code)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise JevError('request failed: ' + type(exc).__name__)


def _unit_number(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and 0 <= value <= 1)


def parse_choice(response, question_id, options):
    """(choice, confidence, probabilities) of one `choice` answer, strictly validated."""
    try:
        answer = response['answers'][question_id]
        choice, probabilities, confidence = answer['choice'], answer['probabilities'], answer['confidence']
    except (KeyError, TypeError):
        raise JevError('response missing choice fields')
    if answer.get('type') != 'choice' or choice not in options:
        raise JevError('unsupported choice')
    if not isinstance(probabilities, dict) or set(probabilities) != set(options):
        raise JevError('probabilities do not match options')
    values = list(probabilities.values())
    if not all(_unit_number(x) for x in values):
        raise JevError('invalid probabilities')
    if abs(sum(values) - 1.0) > 0.02:
        raise JevError('probabilities do not sum to one')
    if not _unit_number(confidence):
        raise JevError('invalid confidence')
    return choice, float(confidence), probabilities
