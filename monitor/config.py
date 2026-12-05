"""Reads monitors.json: the sites to check and how to alert.

{
  "monitors": [
    {"id": "site-vitrine", "name": "Site vitrine", "url": "https://example.ma",
     "interval_minutes": 5, "timeout_seconds": 15, "keyword": "Bienvenue",
     "expect_status": [200, 399], "ssl_warn_days": 14}
  ],
  "alerts": {"failures_before_alert": 2, "email_to": ["ops@example.ma"], "whatsapp_to": ["+212600000000"]}
}

Secrets (SMTP password, WhatsApp token) never go in this file: they come from the environment.
"""
import json
import re

DEFAULTS = {"interval_minutes": 5, "timeout_seconds": 15, "expect_status": [200, 399],
            "ssl_warn_days": 14, "keyword": "", "type": "http"}
ALERT_DEFAULTS = {"failures_before_alert": 2, "email_to": [], "whatsapp_to": []}
ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class ConfigError(ValueError):
    pass


def load(path):
    with open(path, encoding="utf-8") as f:
        return parse(json.load(f))


def parse(data):
    if not isinstance(data, dict) or not isinstance(data.get("monitors"), list):
        raise ConfigError("monitors.json needs a \"monitors\" list")
    monitors, seen = [], set()
    for raw in data["monitors"]:
        m = dict(DEFAULTS, **raw)
        mid = m.get("id", "")
        if not ID.match(str(mid)):
            raise ConfigError(f"invalid monitor id {mid!r}: lower case letters, digits, - and _")
        if mid in seen:
            raise ConfigError(f"duplicate monitor id {mid!r}")
        seen.add(mid)
        if m["type"] != "http":
            raise ConfigError(f"{mid}: unknown type {m['type']!r}")
        if not str(m.get("url", "")).startswith(("http://", "https://")):
            raise ConfigError(f"{mid}: url must start with http:// or https://")
        lo, hi = m["expect_status"]
        if not (100 <= int(lo) <= int(hi) <= 599):
            raise ConfigError(f"{mid}: expect_status must be [low, high] between 100 and 599")
        if not (1 <= float(m["interval_minutes"]) <= 1440):
            raise ConfigError(f"{mid}: interval_minutes must be between 1 and 1440")
        m.setdefault("name", mid)
        monitors.append(m)
    alerts = dict(ALERT_DEFAULTS, **data.get("alerts", {}))
    if int(alerts["failures_before_alert"]) < 1:
        raise ConfigError("failures_before_alert must be 1 or more")
    return {"monitors": monitors, "alerts": alerts}
