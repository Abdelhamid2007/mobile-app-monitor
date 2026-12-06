"""Load tests driven by the platform team, with k6 (https://k6.io), only with the client's written
agreement: the agreement names the address, the most virtual users, the longest duration and the
window of dates; a load test outside of it is refused.

The script browses the pages given (home, a product, the cart...) with a ramp up, a plateau and a
ramp down, and fails when more than 1 % of the requests fail or when p95 goes over the threshold.
Without k6 on the server, the script is still produced, to run by hand: k6 run script.js
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlparse

MAX_VUS = 500
MAX_DURATION_S = 30 * 60
MIN_DURATION_S = 30


class LoadError(ValueError):
    pass


def clean(params, base_url):
    """The load test asked for, checked: {"vus", "duration_s", "paths", "p95_ms", "think_s"}."""
    try:
        vus = int(params.get("vus", 20))
        duration = int(params.get("duration_s", 300))
        p95 = int(params.get("p95_ms", 2000))
        think = float(params.get("think_s", 1))
    except (TypeError, ValueError):
        raise LoadError("valeurs numériques attendues")
    if not 1 <= vus <= MAX_VUS:
        raise LoadError(f"entre 1 et {MAX_VUS} utilisateurs virtuels")
    if not MIN_DURATION_S <= duration <= MAX_DURATION_S:
        raise LoadError(f"durée entre {MIN_DURATION_S} s et {MAX_DURATION_S // 60} min")
    if not 100 <= p95 <= 60000 or not 0 <= think <= 30:
        raise LoadError("seuil p95 ou temps de réflexion hors limites")
    paths = [str(p).strip() for p in params.get("paths") or ["/"] if str(p).strip()]
    if not paths or len(paths) > 10 or any(not p.startswith("/") or len(p) > 300 for p in paths):
        raise LoadError("1 à 10 chemins commençant par /")
    return {"vus": vus, "duration_s": duration, "paths": paths, "p95_ms": p95, "think_s": think,
            "base_url": base_url.rstrip("/")}


def within_consent(plan, consent, now=None):
    """'' when the agreement covers this load test, otherwise why not."""
    now = time.time() if now is None else now
    if not consent or consent.get("revoked"):
        return "Aucun accord écrit du client pour un test de charge."
    d = consent.get("details") or {}
    if urlparse(plan["base_url"]).hostname != urlparse(d.get("base_url", "")).hostname:
        return "L'accord écrit porte sur une autre adresse."
    if plan["vus"] > int(d.get("max_vus", 0)):
        return f"L'accord écrit limite à {d.get('max_vus')} utilisateurs virtuels."
    if plan["duration_s"] > int(d.get("max_duration_min", 0)) * 60:
        return f"L'accord écrit limite la durée à {d.get('max_duration_min')} min."
    if not (d.get("window_start", 0) <= now <= d.get("window_end", 0)):
        return "En dehors de la période autorisée par l'accord écrit."
    return ""


def script(plan):
    ramp = max(10, plan["duration_s"] // 6)
    stages = [{"duration": f"{ramp}s", "target": plan["vus"]},
              {"duration": f"{plan['duration_s'] - 2 * ramp}s", "target": plan["vus"]},
              {"duration": f"{ramp}s", "target": 0}]
    options = {"stages": stages,
               "thresholds": {"http_req_failed": ["rate<0.01"], "http_req_duration": [f"p(95)<{plan['p95_ms']}"]},
               "userAgent": "mobile-app-monitor/load-test (accord écrit du client)"}
    return f"""// Test de charge, généré par mobile-app-monitor. Lancer : k6 run script.js
import http from "k6/http";
import {{ check, sleep }} from "k6";

export const options = {json.dumps(options, indent=2, ensure_ascii=False)};
const BASE = {json.dumps(plan["base_url"])};
const PATHS = {json.dumps(plan["paths"], ensure_ascii=False)};

export default function () {{
  for (const path of PATHS) {{
    const res = http.get(BASE + path, {{ tags: {{ page: path }} }});
    check(res, {{ "réponse 2xx/3xx": (r) => r.status >= 200 && r.status < 400 }});
    sleep({plan["think_s"]});
  }}
}}
"""


def summarize(summary, plan):
    m = summary.get("metrics", {})
    dur = m.get("http_req_duration", {})
    dur = dur.get("values", dur)   # --summary-export (flat) or handleSummary (values)
    failed = m.get("http_req_failed", {})
    failed = failed.get("values", failed)
    reqs = m.get("http_reqs", {})
    reqs = reqs.get("values", reqs)
    p95 = dur.get("p(95)")
    fail_rate = failed.get("rate", failed.get("value"))
    out = {"requests": reqs.get("count"), "rps": round(reqs.get("rate") or 0, 1),
           "avg_ms": round(dur.get("avg") or 0), "p95_ms": round(p95) if p95 is not None else None,
           "max_ms": round(dur.get("max") or 0), "error_rate": round((fail_rate or 0) * 100, 2)}
    out["ok"] = (out["p95_ms"] is not None and out["p95_ms"] < plan["p95_ms"]) and out["error_rate"] < 1
    return out


def run(plan, k6=None, timeout_margin=120):
    """Runs k6 and returns {"ok", "requests", "rps", "avg_ms", "p95_ms", "max_ms", "error_rate"},
    or {"ok": False, "error"} when k6 is missing or fails."""
    k6 = k6 or os.environ.get("K6_BIN") or shutil.which("k6")
    if not k6:
        return {"ok": False, "error": "k6 n'est pas installé sur le serveur : télécharge le script et lance-le à la main."}
    with tempfile.TemporaryDirectory() as tmp:
        path, out = os.path.join(tmp, "script.js"), os.path.join(tmp, "summary.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(script(plan))
        try:
            proc = subprocess.run([k6, "run", "--quiet", "--summary-export", out, path], capture_output=True, text=True,
                                  timeout=plan["duration_s"] + timeout_margin)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "k6 n'a pas fini à temps."}
        if not os.path.isfile(out):
            return {"ok": False, "error": (proc.stderr or proc.stdout or "k6 a échoué").strip()[-300:]}
        with open(out, encoding="utf-8") as f:
            result = summarize(json.load(f), plan)
        result["exit_code"] = proc.returncode
        return result
