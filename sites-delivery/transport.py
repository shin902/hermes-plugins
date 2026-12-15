"""Home Activity's HTTP wire contract, independent of Hermes routing."""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

MAX_BYTES = 64 * 1024
DEFAULT_URL = "http://127.0.0.1:8790/activity/api/deliver"
logger = logging.getLogger(__name__)


def encode_payload(payload):
    """Encode within the wire limit; truncate only the text, on character boundaries."""
    data = dict(payload)
    text = data["text"]
    def encode():
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encoded = encode()
    if len(encoded) <= MAX_BYTES:
        return encoded
    data["truncated"] = True
    data["text"] = ""
    if len(encode()) > MAX_BYTES:
        raise ValueError("Activity metadata exceeds maximum payload size")
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        data["text"] = text[:mid]
        if len(encode()) <= MAX_BYTES:
            low = mid
        else:
            high = mid - 1
    data["text"] = text[:low]
    return encode()


def post(payload, url=DEFAULT_URL):
    """Return the Activity id, or raise on transport/protocol failure."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password:
        raise ValueError("Activity URL must be a loopback HTTP URL without credentials")
    body = encode_payload(payload)
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "X-Activity-Action": "deliver"}, method="POST")
    logger.info("Activity delivery: %d bytes to loopback", len(body))
    # Do not follow redirects to a non-loopback host or via an ambient proxy.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=10) as response:
            if response.status != 201:
                raise RuntimeError(f"Activity returned HTTP {response.status}")
            try:
                result = json.loads(response.read(65536))
            except (UnicodeDecodeError, ValueError) as exc:
                raise RuntimeError("Activity returned invalid JSON") from exc
            if not isinstance(result, dict) or not isinstance(result.get("id"), str) or not result["id"]:
                raise RuntimeError("Activity response has no id")
            return result["id"]
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise RuntimeError(f"Activity returned HTTP {code}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError("Activity connection failed") from exc
