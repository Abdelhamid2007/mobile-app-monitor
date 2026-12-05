"""Classification of every incoming RUM event: VALID, or the first rule it breaks.

Rule order: rate limit, domain, schema, clock skew, duplicate (rate limit and duplicate are decided by
ingest.py, which holds the state). Pure functions, no I/O."""
import re
from urllib.parse import urlsplit

VALID = "VALID"
ERR_SCHEMA = "ERR_SCHEMA"
ERR_DOMAIN = "ERR_DOMAIN"
ERR_CLOCK_SKEW = "ERR_CLOCK_SKEW"
ERR_RATE_LIMIT = "ERR_RATE_LIMIT"
ERR_DUPLICATE = "ERR_DUPLICATE"
CODES = (VALID, ERR_SCHEMA, ERR_DOMAIN, ERR_CLOCK_SKEW, ERR_RATE_LIMIT, ERR_DUPLICATE)

TYPES = ("view", "action", "resource", "error")
CHILD_TYPES = ("action", "resource", "error")
REQUIRED = ("event_id", "session_id", "timestamp", "type")
VITALS = ("lcp", "fcp", "cls", "inp", "ttfb", "fid")
MAX_CLS = 10
FUTURE_S = 24 * 3600        # more than 24 h ahead
PAST_S = 7 * 24 * 3600      # more than 7 days behind
ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,128}$")
TRACE = re.compile(r"^[0-9a-f]{32}$")


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def schema_ok(event):
    """Required fields present and well formed, metric values possible."""
    if not isinstance(event, dict):
        return False
    for f in REQUIRED:
        if event.get(f) in (None, ""):
            return False
    if not (isinstance(event["event_id"], str) and ID.match(event["event_id"])):
        return False
    if not (isinstance(event["session_id"], str) and ID.match(event["session_id"])):
        return False
    if event.get("view_id") not in (None, "") and not (isinstance(event["view_id"], str) and ID.match(event["view_id"])):
        return False
    if not _number(event["timestamp"]) or event["timestamp"] <= 0:
        return False
    if event["type"] not in TYPES:
        return False
    vitals = event.get("vitals")
    if vitals is not None:
        if not isinstance(vitals, dict):
            return False
        for k, v in vitals.items():
            if k not in VITALS or v is None:
                continue
            if not _number(v) or v < 0 or (k == "cls" and v > MAX_CLS):
                return False
    duration = event.get("duration")
    if duration is not None and (not _number(duration) or duration < 0):
        return False
    trace = event.get("trace_id")
    if trace not in (None, "") and not (isinstance(trace, str) and TRACE.match(trace)):
        return False
    for f in ("user_id", "release", "app_version", "url"):
        if event.get(f) is not None and not isinstance(event[f], str):
            return False
    return True


def host_of(origin_or_url):
    try:
        return (urlsplit(origin_or_url or "").hostname or "").lower()
    except ValueError:
        return ""


def domain_ok(host, allowed):
    """host matches an allowed domain exactly, or a wildcard entry "*.example.ma" (sub-domains only)."""
    if not host:
        return False
    for d in allowed or ():
        d = str(d).strip().lower()
        if d.startswith("*."):
            if host.endswith(d[1:]):
                return True
        elif host == d:
            return True
    return False


def clock_ok(timestamp_ms, now):
    ts = timestamp_ms / 1000.0
    return now - PAST_S <= ts <= now + FUTURE_S


def classify(event, allowed_domains, origin, now):
    """VALID or the code of the first stateless rule the event breaks (domain, schema, clock skew).

    origin: the request's Origin header; when absent (server-side senders), the event's page URL."""
    url = event.get("url") if isinstance(event, dict) else None
    if not domain_ok(host_of(origin or (url if isinstance(url, str) else "")), allowed_domains):
        return ERR_DOMAIN
    if not schema_ok(event):
        return ERR_SCHEMA
    if not clock_ok(event["timestamp"], now):
        return ERR_CLOCK_SKEW
    return VALID
