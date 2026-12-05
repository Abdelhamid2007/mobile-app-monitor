"""One check of a website: HTTP status, response time, expected keyword, SSL certificate."""
import os
import socket
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

USER_AGENT = "mobile-app-monitor/1.0 (+https://github.com/Abdelhamid2007/mobile-app-monitor)"
MAX_BODY = 2_000_000   # bytes read to look for the keyword


class _KeepErrorResponses(urllib.request.HTTPErrorProcessor):
    """Follows redirects as usual, but lets 4xx and 5xx answers through as responses,
    so their status is recorded instead of raised."""
    def http_response(self, request, response):
        if 300 <= response.status < 400:
            return super().http_response(request, response)
        return response
    https_response = http_response


def ssl_days_left(host, port=443, timeout=10, context=None):
    """Days before the certificate of host expires (negative when expired)."""
    ctx = context or ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
    return (expires - datetime.now(timezone.utc)).total_seconds() / 86400


def check(monitor, capture_dir=None):
    """One check of any monitor type of monitors.json."""
    if monitor.get("type") == "journey":
        from . import journey
        shot = None
        if capture_dir:
            os.makedirs(capture_dir, exist_ok=True)
            shot = os.path.join(capture_dir, f"{monitor['id']}.png")
        r = journey.run(monitor["journey_data"], screenshot=shot)
        return {"ok": r["ok"], "status": None, "ms": r["ms"], "error": r["error"], "ssl_days": None,
                "steps": r["steps"], "screenshot": r.get("screenshot")}
    return check_http(monitor)


def check_http(monitor, opener=None, ssl_context=None):
    """Returns {"ok", "status", "ms", "error", "ssl_days"} for one monitor of monitors.json."""
    url, timeout = monitor["url"], float(monitor["timeout_seconds"])
    lo, hi = monitor["expect_status"]
    keyword = monitor.get("keyword") or ""
    result = {"ok": False, "status": None, "ms": None, "error": "", "ssl_days": None}
    handlers = [_KeepErrorResponses()]
    if ssl_context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=ssl_context))
    opener = opener or urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    start = time.monotonic()
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_BODY) if keyword else b""
            result["status"] = response.status
        result["ms"] = round((time.monotonic() - start) * 1000)
    except ssl.SSLError as e:
        result["error"] = f"certificat SSL invalide : {e.reason or e}"
        return result
    except urllib.error.URLError as e:
        reason = e.reason
        if isinstance(reason, ssl.SSLError):
            result["error"] = f"certificat SSL invalide : {reason.reason or reason}"
        elif isinstance(reason, socket.timeout):
            result["error"] = f"pas de réponse en {timeout:g} s"
        elif isinstance(reason, socket.gaierror):
            result["error"] = "nom de domaine introuvable (DNS)"
        else:
            result["error"] = f"connexion impossible : {reason}"
        return result
    except (socket.timeout, TimeoutError):
        result["error"] = f"pas de réponse en {timeout:g} s"
        return result
    except (OSError, ValueError) as e:
        result["error"] = f"connexion impossible : {e}"
        return result

    if not (int(lo) <= result["status"] <= int(hi)):
        result["error"] = f"code HTTP {result['status']} (attendu entre {lo} et {hi})"
        return result
    if keyword and keyword.encode("utf-8") not in body:
        result["error"] = f"le texte attendu « {keyword} » est absent de la page"
        return result

    parts = urlsplit(url)
    if parts.scheme == "https":
        try:
            result["ssl_days"] = round(ssl_days_left(parts.hostname, parts.port or 443, timeout, ssl_context), 1)
        except (OSError, ssl.SSLError, ValueError, KeyError):
            pass   # the page answered over HTTPS: the certificate date is a bonus, not a failure
    result["ok"] = True
    return result
