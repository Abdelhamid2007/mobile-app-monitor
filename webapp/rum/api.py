"""The RUM part of the JSON API: projects (one per website or app) and the data they collected.

Every route goes through scope() then own_project(): a project of another client answers 404,
exactly like a monitor of another client."""
import json
import re
import secrets
import time

from ..errors import HTTPError, number, text
from . import stats

RANGES = {"24h": 86400, "7d": 7 * 86400}
RATE_BY_PLAN = {"free": 60, "starter": 600, "pro": 1200, "business": 3000, "enterprise": 10000}
DOMAIN = re.compile(r"^(\*\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
SESSION = r"([A-Za-z0-9_.:\-]{1,128})"
VITALS = ("lcp", "fcp", "cls", "inp", "ttfb")


def new_key():
    return "rum_" + secrets.token_urlsafe(24)


def clean_domains(value):
    if not isinstance(value, list) or not (1 <= len(value) <= 20):
        raise HTTPError(400, "Indique entre 1 et 20 domaines autorisés (ex. boutique.ma, *.boutique.ma).")
    out = []
    for d in value:
        d = str(d).strip().lower().rstrip(".")
        if d.startswith(("http://", "https://")):
            d = d.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
        if not DOMAIN.match(d) or len(d) > 253:
            raise HTTPError(400, f"Domaine invalide : {d or '(vide)'}")
        if d not in out:
            out.append(d)
    return out


def range_seconds(req, default="24h"):
    r = req.query.get("range", default)
    if r not in RANGES:
        raise HTTPError(400, "« range » doit valoir 24h ou 7d.")
    return r, RANGES[r]


def limit_of(req, default=50, high=500):
    return int(number(req.query.get("limit", default), "limit", 1, high))


class RumApi:
    def rum_api_routes(self, R):
        R("GET", r"/api/projects", self.list_projects)
        R("POST", r"/api/projects", self.create_project, admin=True)
        R("GET", r"/api/projects/(\d+)", self.get_project)
        R("PUT", r"/api/projects/(\d+)", self.update_project, admin=True)
        R("DELETE", r"/api/projects/(\d+)", self.delete_project, admin=True)
        R("POST", r"/api/projects/(\d+)/key", self.rotate_project_key, admin=True)
        R("GET", r"/api/projects/(\d+)/sessions", self.list_rum_sessions)
        R("GET", r"/api/projects/(\d+)/sessions/" + SESSION, self.get_rum_session)
        R("GET", r"/api/projects/(\d+)/events", self.list_rum_events)
        R("GET", r"/api/projects/(\d+)/errors", self.list_rum_errors)
        R("GET", r"/api/projects/(\d+)/vitals", self.rum_vitals)

    def own_project(self, org, project_id):
        row = self.db.one("SELECT * FROM rum_projects WHERE id=? AND org_id=?", (int(project_id), org["id"]))
        if not row:
            raise HTTPError(404, "Projet introuvable.")
        row["allowed_domains"] = json.loads(row["allowed_domains"])
        return row

    def project_view(self, p):
        return {k: p[k] for k in ("id", "name", "api_key", "allowed_domains", "rate_per_min", "burst", "created")}

    # Projects
    def list_projects(self, req, user):
        org = self.scope(req, user)
        rows = self.db.all("SELECT * FROM rum_projects WHERE org_id=? ORDER BY name", (org["id"],))
        since = time.time() - 86400
        out = []
        for p in rows:
            p["allowed_domains"] = json.loads(p["allowed_domains"])
            view = self.project_view(p)
            view["sessions_24h"] = self.db.one("SELECT count(*) n FROM rum_sessions WHERE project_id=? AND last_seen>=?",
                                               (p["id"], since))["n"]
            view["events_24h"] = self.db.one("SELECT count(*) n FROM rum_events WHERE project_id=? AND ts>=?", (p["id"], since))["n"]
            out.append(view)
        return {"projects": out}

    def clean_project(self, body, user, org, current=None):
        p = {"name": text(body.get("name", current and current["name"]), "Nom", 1, 80),
             "allowed_domains": json.dumps(clean_domains(body.get("allowed_domains", current and current["allowed_domains"])))}
        default = RATE_BY_PLAN.get(org["plan"], 600)
        if user["role"] in ("owner", "operator") and "rate_per_min" in body:   # the platform team sets limits
            p["rate_per_min"] = int(number(body["rate_per_min"], "Limite par minute", 1, 1_000_000))
        elif current is None:
            p["rate_per_min"] = default
        if "rate_per_min" in p:
            p["burst"] = max(50, p["rate_per_min"] // 3)
        return p

    def create_project(self, req, user):
        org = self.scope(req, user)
        p = self.clean_project(req.json(), user, org)
        pid = self.db.run("INSERT INTO rum_projects (org_id, name, api_key, allowed_domains, rate_per_min, burst, created) "
                          "VALUES (?,?,?,?,?,?,?)", (org["id"], p["name"], new_key(), p["allowed_domains"], p["rate_per_min"],
                                                     p["burst"], time.time()))
        self.db.audit(user["id"], org["id"], "rum.project.create", f"{pid} {p['name']}")
        return 201, self.project_view(self.own_project(org, pid))

    def get_project(self, req, user, project_id):
        org = self.scope(req, user)
        return self.project_view(self.own_project(org, project_id))

    def update_project(self, req, user, project_id):
        org = self.scope(req, user)
        current = self.own_project(org, project_id)
        p = self.clean_project(req.json(), user, org, current)
        self.db.run(f"UPDATE rum_projects SET {', '.join(k + '=?' for k in p)} WHERE id=?", (*p.values(), current["id"]))
        self.rum_limiter.reset(current["id"])
        self.db.audit(user["id"], org["id"], "rum.project.update", f"{current['id']} {p['name']}")
        return self.project_view(self.own_project(org, project_id))

    def delete_project(self, req, user, project_id):
        org = self.scope(req, user)
        p = self.own_project(org, project_id)
        self.db.run("DELETE FROM rum_projects WHERE id=?", (p["id"],))
        self.db.audit(user["id"], org["id"], "rum.project.delete", f"{p['id']} {p['name']}")
        return 204, None

    def rotate_project_key(self, req, user, project_id):
        org = self.scope(req, user)
        p = self.own_project(org, project_id)
        self.db.run("UPDATE rum_projects SET api_key=? WHERE id=?", (new_key(), p["id"]))
        self.db.audit(user["id"], org["id"], "rum.project.key", str(p["id"]))
        return self.project_view(self.own_project(org, project_id))

    # Collected data
    def list_rum_sessions(self, req, user, project_id):
        p = self.own_project(self.scope(req, user), project_id)
        r, secs = range_seconds(req)
        rows = self.db.all(
            "SELECT s.*, (SELECT count(*) FROM rum_views v WHERE v.project_id=s.project_id AND v.session_id=s.session_id) views, "
            "(SELECT count(*) FROM rum_events e WHERE e.project_id=s.project_id AND e.session_id=s.session_id AND e.type='error') errors "
            "FROM rum_sessions s WHERE s.project_id=? AND s.last_seen>=? ORDER BY s.last_seen DESC LIMIT ?",
            (p["id"], time.time() - secs, limit_of(req)))
        for s in rows:
            s.pop("project_id")
            s["duration_ms"] = round((s["last_seen"] - s["started"]) * 1000)
        return {"range": r, "sessions": rows}

    def get_rum_session(self, req, user, project_id, session_id):
        p = self.own_project(self.scope(req, user), project_id)
        s = self.db.one("SELECT * FROM rum_sessions WHERE project_id=? AND session_id=?", (p["id"], session_id))
        if not s:
            raise HTTPError(404, "Session introuvable.")
        s.pop("project_id")
        s["duration_ms"] = round((s["last_seen"] - s["started"]) * 1000)
        views = self.db.all("SELECT view_id, url, ts, lcp, fcp, cls, inp, ttfb FROM rum_views WHERE project_id=? AND session_id=? "
                            "ORDER BY ts", (p["id"], session_id))
        events = [self.event_view(e) for e in self.db.all(
            "SELECT * FROM rum_events WHERE project_id=? AND session_id=? ORDER BY ts, id LIMIT 1000", (p["id"], session_id))]
        return {"session": s, "views": views, "events": events}

    def event_view(self, e):
        e = dict(e)
        e.pop("project_id", None)
        e["data"] = json.loads(e["data"] or "{}")
        return e

    def list_rum_events(self, req, user, project_id):
        p = self.own_project(self.scope(req, user), project_id)
        r, secs = range_seconds(req)
        q, args = "SELECT * FROM rum_events WHERE project_id=? AND ts>=?", [p["id"], time.time() - secs]
        if req.query.get("type"):
            q += " AND type=?"
            args.append(req.query["type"])
        if req.query.get("session_id"):
            q += " AND session_id=?"
            args.append(req.query["session_id"])
        if req.query.get("trace_id"):
            q += " AND trace_id=?"
            args.append(req.query["trace_id"])
        q += " ORDER BY ts DESC, id DESC LIMIT ?"
        args.append(limit_of(req, 100, 1000))
        return {"range": r, "events": [self.event_view(e) for e in self.db.all(q, args)]}

    def list_rum_errors(self, req, user, project_id):
        p = self.own_project(self.scope(req, user), project_id)
        r, secs = range_seconds(req)
        rows = self.db.all("SELECT * FROM rum_events WHERE project_id=? AND type='error' AND ts>=? ORDER BY ts DESC LIMIT 2000",
                           (p["id"], time.time() - secs))
        groups = {}
        for e in rows:
            e = self.event_view(e)
            msg = str(e["data"].get("message") or "(sans message)")[:300]
            g = groups.setdefault(msg, {"message": msg, "count": 0, "sessions": set(), "last_seen": 0, "last": None})
            g["count"] += 1
            g["sessions"].add(e["session_id"])
            if e["ts"] > g["last_seen"]:
                g["last_seen"], g["last"] = e["ts"], e
        out = sorted(groups.values(), key=lambda g: (-g["count"], -g["last_seen"]))
        for g in out:
            g["sessions"] = len(g["sessions"])
        return {"range": r, "errors": out}

    def rum_vitals(self, req, user, project_id):
        p = self.own_project(self.scope(req, user), project_id)
        r, secs = range_seconds(req)
        since = time.time() - secs
        views = self.db.all("SELECT lcp, fcp, cls, inp, ttfb FROM rum_views WHERE project_id=? AND ts>=?", (p["id"], since))
        sessions = self.db.all("SELECT started, last_seen FROM rum_sessions WHERE project_id=? AND last_seen>=?", (p["id"], since))
        out = {k: stats.summary([vw[k] for vw in views]) for k in VITALS}
        out["session_duration_ms"] = stats.summary([(s["last_seen"] - s["started"]) * 1000 for s in sessions])
        return {"range": r, "views": len(views), "sessions": len(sessions), "vitals": out}
