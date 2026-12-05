"""Removes personal data from the rejected payloads kept for the Data Health sample inspector.

Every sample is scrubbed before it is stored, so the database never holds the raw text."""
import json
import re

PREVIEW_MAX = 512

# Order matters: tokens and URLs first, so the number and e-mail rules do not cut them in half
_RULES = [
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b"), "[jwt]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [token]"),
    (re.compile(r"(?i)([?&;](?:access_?token|token|password|passwd|pwd|email|e-mail|mail|phone|tel|key|api_?key|secret)=)[^&#\s\"']*"),
     r"\1[redacted]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    # Moroccan numbers (+212 6…, 00212 7…, 06…, 07…, 05…) and international ones
    (re.compile(r"(?:\+|\b00)212[\s.-]?[5-7](?:[\s.-]?\d){8}\b"), "[phone]"),
    (re.compile(r"\b0[5-7](?:[\s.-]?\d){8}\b"), "[phone]"),
    (re.compile(r"\+\d(?:[\s.-]?\d){7,14}\b"), "[phone]"),
    (re.compile(r"(?i)\b(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}\b|\b(?:[0-9a-f]{1,4}:){1,6}:(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,5})?\b"), "[ip]"),
    (re.compile(r"\b(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}\b"), "[ip]"),
]
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def _card(match):
    digits = re.sub(r"\D", "", match.group(0))
    # an epoch in milliseconds (13 digits starting with 1) is a timestamp, not a card
    if len(digits) == 13 and digits[0] == "1" and digits == match.group(0):
        return match.group(0)
    return "[card]" if _luhn(digits) else match.group(0)


def scrub(text):
    """The text with e-mails, phones, IPs, card numbers, tokens and secret query values masked."""
    if text is None:
        return ""
    text = str(text)
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return _CARD.sub(_card, text)


def preview(obj, limit=PREVIEW_MAX):
    """A scrubbed, compact JSON preview of a payload, at most `limit` characters."""
    if isinstance(obj, str):
        raw = obj
    else:
        try:
            raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str)
        except (TypeError, ValueError):
            raw = repr(obj)
    raw = raw[:limit * 4]   # scrub a bounded amount of text
    out = scrub(raw)
    return out if len(out) <= limit else out[:limit - 1] + "…"
