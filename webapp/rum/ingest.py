"""POST /rum/v1/collect: every event of a batch is classified (VALID or ERR_*), valid ones are stored.

Public route: the project is found by its key (?key= or the X-RUM-Key header), never by a session.
Batches come from the browser SDK by fetch or navigator.sendBeacon (text/plain), cross-origin."""
import json
import os
import time

from ..errors import HTTPError
from . import validate as v

MAX_EVENTS = 500
MAX_DATA = 8192
SDK_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "sdk")
DATA_FIELDS = ("name", "target", "method", "status", "duration", "message", "stack", "source", "kind", "vitals", "data")


def _cut(s, n):
    return s if not isinstance(s, str) or len(s) <= n else s[:n]


def event_data(ev):
    """What is kept of an event besides its indexed columns, at most MAX_DATA bytes of JSON."""
    d = {k: ev[k] for k in DATA_FIELDS if k in ev}
    if "stack" in d:
        d["stack"] = _cut(str(d["stack"]), 4000)
    if "message" in d:
        d["message"] = _cut(str(d["message"]), 1000)
    raw = json.dumps(d, ensure_ascii=False, default=str)
    if len(raw) > MAX_DATA:
        raw = json.dumps({k: d[k] for k in d if k not in ("stack", "data")}, ensure_ascii=False, default=str)[:MAX_DATA]
        try:
            json.loads(raw)
        except ValueError:
            raw = "{}"
    return raw


class Ingest:
    def ingest_routes(self, R):
        R("OPTIONS", r"/rum/v1/collect", self.rum_preflight, public=True, raw=True)
        R("POST", r"/rum/v1/collect", self.rum_collect, public=True, raw=True)
        R("GET", r"/rum/v1/rum\.js", self.rum_sdk, public=True, raw=True)

    # Helpers
    def rum_project_by_key(self, key):
        if not key or len(key) > 100:
            return None
        p = self.db.one("SELECT p.* FROM rum_projects p JOIN orgs o ON o.id = p.org_id WHERE p.api_key=? AND o.active=1", (key,))
        if p:
            p["allowed_domains"] = json.loads(p["allowed_domains"])
        return p

    def rum_cors(self, origin, project):
        headers = [("Vary", "Origin")]
        if origin and project and v.domain_ok(v.host_of(origin), project["allowed_domains"]):
            headers += [("Access-Control-Allow-Origin", origin), ("Access-Control-Allow-Methods", "POST, OPTIONS"),
                        ("Access-Control-Allow-Headers", "Content-Type, X-RUM-Key"), ("Access-Control-Max-Age", "86400")]
        return headers

    def rum_reply(self, status, payload, headers):
        body = json.dumps(payload, ensure_ascii=False).encode()
        return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")] + headers, body

    def rum_key(self, req):
        return req.query.get("key") or req.header("X-RUM-Key")

    # Routes
    def rum_preflight(self, req, _user):
        project = self.rum_project_by_key(self.rum_key(req))
        return 204, self.rum_cors(req.header("Origin"), project), b""

    def rum_sdk(self, req, _user):
        with open(os.path.join(SDK_DIR, "rum.js"), "rb") as f:
            body = f.read()
        return 200, [("Content-Type", "application/javascript; charset=utf-8"), ("Cache-Control", "public, max-age=3600"),
                     ("Access-Control-Allow-Origin", "*"), ("Cross-Origin-Resource-Policy", "cross-origin")], body

    def rum_collect(self, req, _user):
        now = self.rum_clock()
        origin = req.header("Origin")
        project = self.rum_project_by_key(self.rum_key(req))
        if not project:
            return self.rum_reply(401, {"error": "Clé RUM inconnue."}, [("Vary", "Origin")])
        headers, pid = self.rum_cors(origin, project), project["id"]
        try:
            body = req.json()
        except HTTPError as e:   # unreadable batch: one rejected payload, so Data Health shows it
            if e.status == 413:
                return self.rum_reply(413, {"error": e.message}, headers)
            self.rum_health.observe(pid, None, v.ERR_SCHEMA, now)
            return self.rum_reply(400, {"error": e.message, "results": [v.ERR_SCHEMA]}, headers)
        events = body.get("events")
        if not isinstance(events, list) or not events:
            self.rum_health.observe(pid, body, v.ERR_SCHEMA, now)
            return self.rum_reply(400, {"error": "« events » doit être une liste non vide.", "results": [v.ERR_SCHEMA]}, headers)
        if len(events) > MAX_EVENTS:
            return self.rum_reply(413, {"error": f"{MAX_EVENTS} événements au plus par envoi."}, headers)
        sdk_obj = body.get("sdk")
        sdk = body.get("sdk_version") or (sdk_obj.get("version") if isinstance(sdk_obj, dict) else None)
        sdk = sdk if isinstance(sdk, str) else None
        for ev in events:
            if isinstance(ev, dict):
                own = ev.get("sdk_version")
                ev["sdk_version"] = _cut(own if isinstance(own, str) and own else (sdk or "unknown"), 32)

        allowed = self.rum_limiter.take(pid, len(events), project["rate_per_min"], project["burst"])
        codes = []
        for i, ev in enumerate(events):
            if i >= allowed:
                code = v.ERR_RATE_LIMIT
            else:
                code = v.classify(ev, project["allowed_domains"], origin, now)
                if code == v.VALID and not self.rum_recent.add(pid, ev["event_id"]):
                    code = v.ERR_DUPLICATE
            codes.append(code)

        valid = [i for i, c in enumerate(codes) if c == v.VALID]
        if valid:
            for i in self.rum_store(pid, [events[i] for i in valid], now, valid):
                codes[i] = v.ERR_DUPLICATE   # already stored (another process, or forgotten by the memory set)
        for ev, code in zip(events, codes):
            self.rum_health.observe(pid, ev, code, now)
        counts = {}
        for c in codes:
            counts[c] = counts.get(c, 0) + 1
        return self.rum_reply(202, {"accepted": counts.get(v.VALID, 0), "counts": counts, "results": codes}, headers)

    def rum_store(self, pid, events, now, positions):
        """Writes valid events in one transaction; returns the positions that were duplicates in the database."""
        dupes = []
        c = self.db.conn()
        with c:
            for pos, ev in zip(positions, events):
                ts = ev["timestamp"] / 1000.0
                release = ev.get("release") or ev.get("app_version")
                user_id = ev.get("user_id") or None
                cur = c.execute(
                    "INSERT OR IGNORE INTO rum_events (project_id, event_id, session_id, view_id, type, ts, received, user_id, "
                    "release, trace_id, sdk_version, url, data) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, ev["event_id"], ev["session_id"], ev.get("view_id") or None, ev["type"], ts, now, user_id,
                     release, ev.get("trace_id") or None, ev["sdk_version"], _cut(ev.get("url") or "", 2000), event_data(ev)))
                if cur.rowcount == 0:
                    dupes.append(pos)
                    continue
                if ev["type"] == "view":   # a page load opens or extends the session and records the view
                    c.execute(
                        "INSERT INTO rum_sessions (project_id, session_id, started, last_seen, user_id, release, sdk_version) "
                        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id, session_id) DO UPDATE SET "
                        "started=min(started, excluded.started), last_seen=max(last_seen, excluded.last_seen), "
                        "user_id=coalesce(excluded.user_id, user_id), release=coalesce(excluded.release, release), "
                        "sdk_version=excluded.sdk_version",
                        (pid, ev["session_id"], ts, ts, user_id, release, ev["sdk_version"]))
                    if ev.get("view_id"):
                        vit = ev.get("vitals") or {}
                        c.execute(
                            "INSERT INTO rum_views (project_id, view_id, session_id, url, ts, lcp, fcp, cls, inp, ttfb, fid) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(project_id, view_id) DO UPDATE SET "
                            "url=CASE WHEN excluded.url != '' THEN excluded.url ELSE url END, ts=min(ts, excluded.ts), "
                            "lcp=coalesce(excluded.lcp, lcp), fcp=coalesce(excluded.fcp, fcp), cls=coalesce(excluded.cls, cls), "
                            "inp=coalesce(excluded.inp, inp), ttfb=coalesce(excluded.ttfb, ttfb), fid=coalesce(excluded.fid, fid)",
                            (pid, ev["view_id"], ev["session_id"], _cut(ev.get("url") or "", 2000), ts,
                             *[vit.get(k) for k in ("lcp", "fcp", "cls", "inp", "ttfb", "fid")]))
                else:   # a child event only extends a session that exists (otherwise it is an orphan)
                    c.execute("UPDATE rum_sessions SET last_seen=max(last_seen, ?), user_id=coalesce(?, user_id) "
                              "WHERE project_id=? AND session_id=?", (ts, user_id, pid, ev["session_id"]))
        return dupes

    def rum_clock(self):
        return time.time()
