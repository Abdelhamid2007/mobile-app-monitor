"""The WSGI application: JSON API, static files of the interface, public status pages.

Runs on the standard library's threaded server (`python3 -m webapp serve`) or behind any WSGI
server (gunicorn webapp.server:application, with WEBAPP_DB set)."""
import json
import mimetypes
import os
import re
import threading
import time
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from monitor import cli as monitor_cli
from monitor import journey as journeys
from monitor import report
from monitor.store import Store

from . import auth, github
from . import db as dbm

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAY = 86400
MAX_BODY = 256 * 1024
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE = re.compile(r"^\+\d{8,15}$")
SECURITY_HEADERS = [
    ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"),
    ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
]


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


class Request:
    def __init__(self, environ):
        self.environ = environ
        self.method = environ.get("REQUEST_METHOD", "GET").upper()
        self.path = environ.get("PATH_INFO", "/") or "/"
        self.query = {k: v[-1] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
        cookie = SimpleCookie(environ.get("HTTP_COOKIE", ""))
        self.cookies = {k: m.value for k, m in cookie.items()}
        self._body = None

    def header(self, name):
        return self.environ.get("HTTP_" + name.upper().replace("-", "_"), "")

    def json(self):
        if self._body is None:
            try:
                length = int(self.environ.get("CONTENT_LENGTH") or 0)
            except ValueError:
                length = 0
            if length > MAX_BODY:
                raise HTTPError(413, "Requête trop grande.")
            raw = self.environ["wsgi.input"].read(length) if length else b""
            try:
                self._body = json.loads(raw or b"{}")
            except ValueError:
                raise HTTPError(400, "JSON invalide.")
            if not isinstance(self._body, dict):
                raise HTTPError(400, "Un objet JSON est attendu.")
        return self._body

    def client_ip(self):
        return self.environ.get("REMOTE_ADDR", "?")


def text(value, field, low=0, high=200):
    value = str(value if value is not None else "").strip()
    if not (low <= len(value) <= high):
        raise HTTPError(400, f"« {field} » doit faire entre {low} et {high} caractères.")
    return value


def number(value, field, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise HTTPError(400, f"« {field} » doit être un nombre.")
    if not (low <= n <= high):
        raise HTTPError(400, f"« {field} » doit être entre {low:g} et {high:g}.")
    return n


class App:
    def __init__(self, db_path, scheduler=None, env=None, secure_cookies=None):
        self.db = dbm.DB(db_path)
        self.db_path = db_path
        self.scheduler = scheduler
        self.env = os.environ if env is None else env
        self.secure = (self.env.get("WEBAPP_SECURE_COOKIES", "1") == "1") if secure_cookies is None else secure_cookies
        self.throttle = auth.Throttle()
        self.local = threading.local()
        self.capture_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "captures")
        Store(db_path).close()   # creates the history tables
        self.routes = []
        R = self.route
        R("POST", r"/api/login", self.login, public=True)
        R("POST", r"/api/logout", self.logout)
        R("GET", r"/api/me", self.me)
        R("POST", r"/api/me/password", self.change_password)
        R("GET", r"/api/plans", self.plans)
        R("GET", r"/api/monitors", self.list_monitors)
        R("POST", r"/api/monitors", self.create_monitor, admin=True)
        R("GET", r"/api/monitors/(\d+)", self.get_monitor)
        R("PUT", r"/api/monitors/(\d+)", self.update_monitor, admin=True)
        R("DELETE", r"/api/monitors/(\d+)", self.delete_monitor, admin=True)
        R("POST", r"/api/monitors/(\d+)/run", self.run_monitor)
        R("GET", r"/api/monitors/(\d+)/series", self.series)
        R("GET", r"/api/monitors/(\d+)/capture", self.capture)
        R("GET", r"/api/incidents", self.list_incidents)
        R("GET", r"/api/settings", self.get_settings)
        R("PUT", r"/api/settings", self.update_settings, admin=True)
        R("GET", r"/api/team", self.list_team)
        R("POST", r"/api/team", self.add_member, admin=True)
        R("DELETE", r"/api/team/(\d+)", self.remove_member, admin=True)
        R("GET", r"/api/report", self.monthly_report)
        R("GET", r"/api/admin/overview", self.admin_overview, owner=True)
        R("GET", r"/api/admin/orgs", self.admin_orgs, owner=True)
        R("POST", r"/api/admin/orgs", self.admin_create_org, owner=True)
        R("PUT", r"/api/admin/orgs/(\d+)", self.admin_update_org, owner=True)
        R("DELETE", r"/api/admin/orgs/(\d+)", self.admin_delete_org, owner=True)
        R("POST", r"/api/admin/users/(\d+)/password", self.admin_reset_password, owner=True)
        R("GET", r"/api/admin/audit", self.admin_audit, owner=True)
        R("GET", r"/api/admin/tests", self.admin_tests, owner=True)
        R("POST", r"/api/admin/tests", self.admin_start_test, owner=True)
        R("GET", r"/status/([a-z0-9-]+)", self.public_status, public=True, raw=True)

    # Plumbing
    def route(self, method, pattern, handler, public=False, admin=False, owner=False, raw=False):
        self.routes.append((method, re.compile(pattern + "$"), handler, public, admin, owner, raw))

    def store(self):
        s = getattr(self.local, "store", None)
        if s is None:
            s = self.local.store = Store(self.db_path)
        return s

    def __call__(self, environ, start_response):
        req = Request(environ)
        try:
            status, headers, body = self.dispatch(req)
        except HTTPError as e:
            status, headers, body = e.status, [("Content-Type", "application/json; charset=utf-8")], \
                json.dumps({"error": e.message}, ensure_ascii=False).encode()
        except Exception as e:   # never show a trace to a visitor
            print(f"webapp: {req.method} {req.path}: {type(e).__name__}: {e}", flush=True)
            status, headers, body = 500, [("Content-Type", "application/json; charset=utf-8")], \
                json.dumps({"error": "Erreur interne du serveur."}, ensure_ascii=False).encode()
        reasons = {200: "OK", 201: "Created", 204: "No Content", 400: "Bad Request", 401: "Unauthorized",
                   403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 409: "Conflict",
                   413: "Payload Too Large", 429: "Too Many Requests", 500: "Internal Server Error",
                   502: "Bad Gateway"}
        start_response(f"{status} {reasons.get(status, 'OK')}", headers + SECURITY_HEADERS +
                       [("Content-Length", str(len(body)))])
        return [body]

    def dispatch(self, req):
        if not req.path.startswith(("/api/", "/status/")):
            return self.static(req)
        allowed = False
        for method, pattern, handler, public, admin, owner, raw in self.routes:
            match = pattern.match(req.path)
            if not match:
                continue
            allowed = True
            if method != req.method:
                continue
            user = None
            if not public:
                user = auth.session_user(self.db, req.cookies.get(auth.COOKIE))
                if not user:
                    raise HTTPError(401, "Connecte-toi pour continuer.")
                if req.method != "GET" and req.header("X-CSRF-Token") != user["csrf"]:
                    raise HTTPError(403, "Jeton de sécurité invalide : recharge la page.")
                if owner and user["role"] != "owner":
                    raise HTTPError(403, "Réservé au propriétaire de la plateforme.")
                if admin and user["role"] not in ("owner", "admin"):
                    raise HTTPError(403, "Réservé aux administrateurs de ton entreprise.")
            result = handler(req, user, *match.groups()) if not public or user else handler(req, None, *match.groups())
            if raw:
                return result
            status, payload, extra = (result + ([],))[:3] if isinstance(result, tuple) else (200, result, [])
            body = b"" if status == 204 else json.dumps(payload, ensure_ascii=False).encode()
            return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")] + extra, body
        raise HTTPError(405 if allowed else 404, "Méthode non autorisée." if allowed else "Introuvable.")

    def static(self, req):
        if req.method not in ("GET", "HEAD"):
            raise HTTPError(405, "Méthode non autorisée.")
        name = req.path.lstrip("/") or "index.html"
        path = os.path.realpath(os.path.join(STATIC, name))
        if not path.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(path):
            path = os.path.join(STATIC, "index.html")   # the interface routes itself (#/...)
        with open(path, "rb") as f:
            body = f.read()
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        cache = "no-cache" if path.endswith(".html") else "max-age=300"
        return 200, [("Content-Type", ctype), ("Cache-Control", cache)], body

    def scope(self, req, user):
        """The client an action is about: their own, or the one the owner picked (?org=)."""
        if user["role"] == "owner":
            org_id = req.query.get("org")
            if not org_id or not org_id.isdigit():
                raise HTTPError(400, "Choisis d'abord un client.")
            org = self.db.org(int(org_id))
        else:
            org = self.db.org(user["org_id"])
        if not org:
            raise HTTPError(404, "Client introuvable.")
        return org

    def own_monitor(self, org, monitor_id):
        row = self.db.one("SELECT * FROM monitors WHERE id=? AND org_id=?", (int(monitor_id), org["id"]))
        if not row:
            raise HTTPError(404, "Moniteur introuvable.")
        return row

    # Session
    def login(self, req, _user):
        body = req.json()
        email = str(body.get("email", "")).strip().lower()
        key = f"{email}|{req.client_ip()}"
        if self.throttle.blocked(key):
            raise HTTPError(429, "Trop d'essais. Réessaie dans 15 minutes.")
        user = self.db.one("SELECT * FROM users WHERE email=?", (email,))
        if not user or not auth.verify_password(str(body.get("password", "")), user["password"]):
            self.throttle.fail(key)
            raise HTTPError(401, "E-mail ou mot de passe incorrect.")
        if user["org_id"]:
            org = self.db.org(user["org_id"])
            if not org or not org["active"]:
                raise HTTPError(403, "Ce compte client est suspendu. Contacte ton fournisseur.")
        self.throttle.clear(key)
        token, csrf = auth.new_session(self.db, user["id"])
        self.db.audit(user["id"], user["org_id"], "login")
        cookie = f"{auth.COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={auth.SESSION_DAYS * DAY}"
        if self.secure:
            cookie += "; Secure"
        return 200, {"ok": True, "csrf": csrf}, [("Set-Cookie", cookie)]

    def logout(self, req, user):
        auth.end_session(self.db, user["token"])
        return 200, {"ok": True}, [("Set-Cookie", f"{auth.COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")]

    def me(self, req, user):
        org = self.db.org(user["org_id"]) if user["org_id"] else None
        return {"id": user["id"], "email": user["email"], "name": user["name"], "role": user["role"], "csrf": user["csrf"],
                "org": org and {"id": org["id"], "name": org["name"], "slug": org["slug"], "plan": org["plan"]}}

    def change_password(self, req, user):
        body = req.json()
        if not auth.verify_password(str(body.get("current", "")), user["password"]):
            raise HTTPError(400, "Le mot de passe actuel est incorrect.")
        new = str(body.get("new", ""))
        problem = auth.password_problem(new)
        if problem:
            raise HTTPError(400, problem)
        self.db.run("UPDATE users SET password=? WHERE id=?", (auth.hash_password(new), user["id"]))
        self.db.run("DELETE FROM sessions WHERE user_id=? AND token<>?", (user["id"], user["token"]))
        return {"ok": True}

    def plans(self, req, user):
        return dbm.PLANS

    # Monitors
    def monitor_view(self, row, now, detail=False):
        store, cid = self.store(), dbm.check_id(row)
        last = store.last_checks(cid, 1)
        incident = store.open_incident(cid)
        state = "paused" if row["paused"] else "down" if incident else "unknown" if not last else \
            "up" if last[0]["ok"] else "degraded"
        view = {k: row[k] for k in ("id", "name", "type", "url", "interval_minutes", "timeout_seconds", "keyword",
                                    "expect_low", "expect_high", "ssl_warn_days", "paused")}
        view.update(state=state, last=last[0] if last else None,
                    uptime={k: store.stats(cid, now - d * DAY, now + 1)["uptime"] for k, d in (("24h", 1), ("7d", 7), ("30d", 30))},
                    stats_24h=store.stats(cid, now - DAY, now + 1),
                    incident=incident)
        if detail:
            view["journey"] = json.loads(row["journey"]) if row["journey"] else None
            view["incidents"] = store.incidents(cid, since=now - 90 * DAY)[:50]
            view["recent"] = [dict(c, steps=json.loads(c["steps"]) if c.get("steps") else None)
                              for c in store.last_checks(cid, 30)]
            view["has_capture"] = os.path.isfile(os.path.join(self.capture_dir, f"{cid}.png"))
        return view

    def list_monitors(self, req, user):
        org, now = self.scope(req, user), time.time()
        return {"org": {"id": org["id"], "name": org["name"], "plan": org["plan"], "slug": org["slug"],
                        "status_page_public": bool(org["status_page_public"])},
                "monitors": [self.monitor_view(r, now) for r in self.db.monitors(org["id"])]}

    def get_monitor(self, req, user, monitor_id):
        org = self.scope(req, user)
        return self.monitor_view(self.own_monitor(org, monitor_id), time.time(), detail=True)

    def clean_monitor(self, body, org, current=None):
        plan = dbm.PLANS.get(org["plan"], dbm.PLANS["starter"])
        kind = body.get("type", current["type"] if current else "http")
        if kind not in ("http", "journey"):
            raise HTTPError(400, "Type inconnu.")
        m = {"name": text(body.get("name"), "Nom", 1, 80), "type": kind,
             "interval_minutes": number(body.get("interval_minutes", 5 if kind == "http" else 15), "Intervalle",
                                        plan["min_interval"], 1440),
             "timeout_seconds": number(body.get("timeout_seconds", 15), "Délai", 1, 60),
             "keyword": text(body.get("keyword", ""), "Texte attendu", 0, 200),
             "expect_low": int(number(body.get("expect_low", 200), "Code minimal", 100, 599)),
             "expect_high": int(number(body.get("expect_high", 399), "Code maximal", 100, 599)),
             "ssl_warn_days": int(number(body.get("ssl_warn_days", 14), "Alerte SSL", 0, 90)),
             "paused": 1 if body.get("paused") else 0, "journey": None}
        if m["expect_low"] > m["expect_high"]:
            raise HTTPError(400, "Le code minimal doit être inférieur au code maximal.")
        if kind == "journey":
            data = body.get("journey")
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except ValueError:
                    raise HTTPError(400, "Le parcours n'est pas un JSON valide.")
            if not isinstance(data, dict):
                raise HTTPError(400, "Le parcours est requis pour ce type de moniteur.")
            try:
                data = journeys.validate(data)
            except journeys.JourneyError as e:
                raise HTTPError(400, f"Parcours invalide : {e}")
            m["journey"], m["url"] = json.dumps(data, ensure_ascii=False), data["url"]
        else:
            m["url"] = text(body.get("url"), "Adresse", 8, 500)
            if not m["url"].startswith(("http://", "https://")):
                raise HTTPError(400, "L'adresse doit commencer par http:// ou https://.")
        rows = [r for r in self.db.monitors(org["id"]) if not current or r["id"] != current["id"]]
        if len(rows) + 1 > plan["monitors"]:
            raise HTTPError(409, f"Le plan {plan['label']} permet {plan['monitors']} moniteur(s). Passe à un plan supérieur.")
        if kind == "journey" and sum(1 for r in rows if r["type"] == "journey") + 1 > plan["journeys"]:
            raise HTTPError(409, f"Le plan {plan['label']} permet {plan['journeys']} parcours.")
        return m

    def create_monitor(self, req, user):
        org = self.scope(req, user)
        m = self.clean_monitor(req.json(), org)
        cols = ", ".join(m)
        mid = self.db.run(f"INSERT INTO monitors (org_id, {cols}, created) VALUES (?, {', '.join('?' * len(m))}, ?)",
                          (org["id"], *m.values(), time.time()))
        self.db.audit(user["id"], org["id"], "monitor.create", f"{mid} {m['name']}")
        return 201, self.monitor_view(self.own_monitor(org, mid), time.time())

    def update_monitor(self, req, user, monitor_id):
        org = self.scope(req, user)
        current = self.own_monitor(org, monitor_id)
        m = self.clean_monitor(req.json(), org, current)
        self.db.run(f"UPDATE monitors SET {', '.join(k + '=?' for k in m)} WHERE id=?", (*m.values(), current["id"]))
        self.db.audit(user["id"], org["id"], "monitor.update", f"{current['id']} {m['name']}")
        return self.monitor_view(self.own_monitor(org, monitor_id), time.time())

    def delete_monitor(self, req, user, monitor_id):
        org = self.scope(req, user)
        row = self.own_monitor(org, monitor_id)
        self.forget_history([row])
        self.db.run("DELETE FROM monitors WHERE id=?", (row["id"],))
        self.db.audit(user["id"], org["id"], "monitor.delete", f"{row['id']} {row['name']}")
        return 204, None

    def forget_history(self, rows):
        s = self.store()
        with s.db:
            for r in rows:
                cid = dbm.check_id(r)
                for table in ("checks", "incidents", "notices"):
                    s.db.execute(f"DELETE FROM {table} WHERE monitor=?", (cid,))

    def run_monitor(self, req, user, monitor_id):
        org = self.scope(req, user)
        row = self.own_monitor(org, monitor_id)
        cfg = dbm.org_config(self.db, org, [row])
        out = monitor_cli.run_checks(cfg, self.store(), force=True, capture_dir=self.capture_dir, env=self.env)
        self.db.audit(user["id"], org["id"], "monitor.run", str(row["id"]))
        result = out[0][1] if out else {}
        result.pop("screenshot", None)
        return {"result": result, "monitor": self.monitor_view(row, time.time())}

    def series(self, req, user, monitor_id):
        org = self.scope(req, user)
        row = self.own_monitor(org, monitor_id)
        hours = number(req.query.get("hours", 24), "Période", 1, 24 * 90)
        now, cid = time.time(), dbm.check_id(row)
        rows = self.store().db.execute("SELECT ts, ok, ms FROM checks WHERE monitor=? AND ts>=? ORDER BY ts",
                                       (cid, now - hours * 3600)).fetchall()
        points, buckets = [], max(1, len(rows) // 300 + (1 if len(rows) % 300 else 0))
        for i in range(0, len(rows), buckets):   # at most ~300 points: average time, worst state
            chunk = rows[i:i + buckets]
            times = [r[2] for r in chunk if r[1] and r[2] is not None]
            points.append({"ts": chunk[-1][0], "ok": all(r[1] for r in chunk), "failed": sum(1 for r in chunk if not r[1]),
                           "ms": round(sum(times) / len(times)) if times else None, "n": len(chunk)})
        days = []
        start = now - (now % DAY)
        for d in range(89, -1, -1):
            lo = start - d * DAY
            s = self.store().stats(cid, lo, lo + DAY)
            days.append({"day": lo, "uptime": s["uptime"], "checks": s["checks"]})
        return {"points": points, "days": days, "stats": self.store().stats(cid, now - hours * 3600, now + 1)}

    def capture(self, req, user, monitor_id):
        org = self.scope(req, user)
        row = self.own_monitor(org, monitor_id)
        path = os.path.join(self.capture_dir, f"{dbm.check_id(row)}.png")
        if not os.path.isfile(path):
            raise HTTPError(404, "Pas de capture.")
        with open(path, "rb") as f:
            import base64
            return {"png": base64.b64encode(f.read()).decode(), "ts": os.path.getmtime(path)}

    def list_incidents(self, req, user):
        org = self.scope(req, user)
        names = {dbm.check_id(r): r["name"] for r in self.db.monitors(org["id"])}
        since = time.time() - number(req.query.get("days", 30), "Période", 1, 365) * DAY
        out = [dict(i, monitor_name=names[i["monitor"]], monitor_id=int(i["monitor"][1:]))
               for i in self.store().incidents(since=since) if i["monitor"] in names]
        return {"incidents": out}

    # Settings and team
    def get_settings(self, req, user):
        org = self.scope(req, user)
        return {k: org[k] for k in ("name", "plan", "failures_before_alert", "email_to", "whatsapp_to")} | \
            {"status_page_public": bool(org["status_page_public"]), "slug": org["slug"],
             "channels": {"email": bool(self.env.get("SMTP_HOST")),
                          "whatsapp": bool(self.env.get("WHATSAPP_TOKEN") and self.env.get("WHATSAPP_PHONE_ID"))}}

    def update_settings(self, req, user):
        org, body = self.scope(req, user), req.json()
        emails = [str(e).strip() for e in body.get("email_to", []) if str(e).strip()]
        phones = [re.sub(r"[\s.-]", "", str(p)) for p in body.get("whatsapp_to", []) if str(p).strip()]
        bad = [e for e in emails if not EMAIL.match(e)] + [p for p in phones if not PHONE.match(p)]
        if bad:
            raise HTTPError(400, f"Adresse ou numéro invalide : {bad[0]} (numéros au format +212...).")
        if len(emails) > 20 or len(phones) > 10:
            raise HTTPError(400, "Trop de destinataires.")
        n = int(number(body.get("failures_before_alert", 2), "Échecs avant alerte", 1, 10))
        self.db.run("UPDATE orgs SET failures_before_alert=?, email_to=?, whatsapp_to=?, status_page_public=? WHERE id=?",
                    (n, json.dumps(emails), json.dumps(phones), 1 if body.get("status_page_public") else 0, org["id"]))
        self.db.audit(user["id"], org["id"], "settings.update")
        return self.get_settings(req, user)

    def list_team(self, req, user):
        org = self.scope(req, user)
        return {"users": self.db.all("SELECT id, email, name, role, created, last_login FROM users WHERE org_id=? "
                                     "ORDER BY email", (org["id"],))}

    def add_member(self, req, user):
        org, body = self.scope(req, user), req.json()
        email = str(body.get("email", "")).strip().lower()
        if not EMAIL.match(email):
            raise HTTPError(400, "Adresse e-mail invalide.")
        role = body.get("role", "member")
        if role not in ("admin", "member"):
            raise HTTPError(400, "Rôle inconnu.")
        password = str(body.get("password", ""))
        problem = auth.password_problem(password)
        if problem:
            raise HTTPError(400, problem)
        if self.db.one("SELECT 1 FROM users WHERE email=?", (email,)):
            raise HTTPError(409, "Cette adresse a déjà un compte.")
        uid = self.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (?,?,?,?,?,?)",
                          (org["id"], email, text(body.get("name", ""), "Nom", 0, 80), role,
                           auth.hash_password(password), time.time()))
        self.db.audit(user["id"], org["id"], "team.add", email)
        return 201, {"id": uid}

    def remove_member(self, req, user, user_id):
        org = self.scope(req, user)
        if int(user_id) == user["id"]:
            raise HTTPError(400, "Tu ne peux pas supprimer ton propre compte.")
        target = self.db.one("SELECT * FROM users WHERE id=? AND org_id=?", (int(user_id), org["id"]))
        if not target:
            raise HTTPError(404, "Utilisateur introuvable.")
        self.db.run("DELETE FROM users WHERE id=?", (target["id"],))
        self.db.audit(user["id"], org["id"], "team.remove", target["email"])
        return 204, None

    def monthly_report(self, req, user):
        org = self.scope(req, user)
        month = req.query.get("month") or monitor_cli.last_month()
        try:
            report.month_bounds(month)
        except ValueError:
            raise HTTPError(400, "Mois attendu au format AAAA-MM.")
        html = report.monthly_report(dbm.org_config(self.db, org), self.store(), month, org["name"],
                                     number(req.query.get("sla", 99.5), "SLA", 50, 100))
        return {"html": html, "month": month}

    def public_status(self, req, _user, slug):
        org = self.db.one("SELECT id FROM orgs WHERE slug=? AND active=1 AND status_page_public=1", (slug,))
        if not org:
            raise HTTPError(404, "Page d'état introuvable.")
        org = self.db.org(org["id"])
        cfg = dbm.org_config(self.db, org, [r for r in self.db.monitors(org["id"]) if not r["paused"]])
        html = report.status_page(cfg, self.store(), title=f"État des services, {org['name']}")
        return 200, [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "max-age=30")], html.encode()

    # Owner
    def admin_overview(self, req, user):
        now, store = time.time(), self.store()
        orgs = self.db.all("SELECT * FROM orgs ORDER BY name COLLATE NOCASE")
        monitors = self.db.monitors()
        by_org = {}
        for m in monitors:
            by_org.setdefault(m["org_id"], []).append(m)
        day = store.db.execute("SELECT COUNT(*), SUM(1 - ok), AVG(CASE WHEN ok THEN ms END) FROM checks WHERE ts>=?",
                               (now - DAY,)).fetchone()
        hourly = [dict(r) for r in store.db.execute(
            "SELECT CAST(ts / 3600 AS INTEGER) * 3600 AS hour, COUNT(*) AS checks, SUM(1 - ok) AS failed "
            "FROM checks WHERE ts>=? GROUP BY hour ORDER BY hour", (now - DAY,))]
        clients, open_incidents = [], []
        for o in orgs:
            rows = by_org.get(o["id"], [])
            ups = [store.stats(dbm.check_id(r), now - DAY, now + 1)["uptime"] for r in rows]
            ups = [u for u in ups if u is not None]
            down = [r for r in rows if store.open_incident(dbm.check_id(r))]
            for r in down:
                inc = store.open_incident(dbm.check_id(r))
                open_incidents.append({"org": o["name"], "org_id": o["id"], "monitor": r["name"], "monitor_id": r["id"],
                                       "started": inc["started"], "cause": inc["cause"]})
            last = self.db.one("SELECT MAX(last_login) AS t FROM users WHERE org_id=?", (o["id"],))
            clients.append({"id": o["id"], "name": o["name"], "slug": o["slug"], "plan": o["plan"], "active": bool(o["active"]),
                            "monitors": len(rows), "down": len(down), "uptime_24h": round(sum(ups) / len(ups), 3) if ups else None,
                            "users": self.db.one("SELECT COUNT(*) AS n FROM users WHERE org_id=?", (o["id"],))["n"],
                            "last_login": last["t"], "created": o["created"]})
        mrr = sum(dbm.PLANS[o["plan"]]["price_mad"] or 0 for o in orgs if o["active"] and o["plan"] in dbm.PLANS)
        size = sum(os.path.getsize(p) for p in (self.db_path, self.db_path + "-wal") if os.path.exists(p))
        return {"totals": {"clients": len(orgs), "active_clients": sum(1 for o in orgs if o["active"]),
                           "monitors": len(monitors), "journeys": sum(1 for m in monitors if m["type"] == "journey"),
                           "users": self.db.one("SELECT COUNT(*) AS n FROM users WHERE role<>'owner'")["n"],
                           "checks_24h": day[0], "failed_24h": day[1] or 0, "avg_ms_24h": round(day[2]) if day[2] else None,
                           "open_incidents": len(open_incidents), "mrr_mad": mrr},
                "hourly": hourly, "clients": clients, "open_incidents": open_incidents,
                "scheduler": self.scheduler.snapshot() if self.scheduler else None,
                "system": {"db_bytes": size, "time": now,
                           "channels": {"email": bool(self.env.get("SMTP_HOST")),
                                        "whatsapp": bool(self.env.get("WHATSAPP_TOKEN")),
                                        "github": bool(self.env.get("GITHUB_TOKEN"))}}}

    def admin_orgs(self, req, user):
        orgs = self.db.all("SELECT * FROM orgs ORDER BY name COLLATE NOCASE")
        for o in orgs:
            o["users"] = self.db.all("SELECT id, email, name, role, last_login FROM users WHERE org_id=? ORDER BY email", (o["id"],))
            o["email_to"], o["whatsapp_to"] = json.loads(o["email_to"]), json.loads(o["whatsapp_to"])
        return {"orgs": orgs}

    def admin_create_org(self, req, user):
        body = req.json()
        name = text(body.get("name"), "Nom du client", 2, 80)
        plan = body.get("plan", "starter")
        if plan not in dbm.PLANS:
            raise HTTPError(400, "Plan inconnu.")
        email = str(body.get("admin_email", "")).strip().lower()
        if not EMAIL.match(email):
            raise HTTPError(400, "Adresse e-mail de l'administrateur invalide.")
        if self.db.one("SELECT 1 FROM users WHERE email=?", (email,)):
            raise HTTPError(409, "Cette adresse a déjà un compte.")
        password = str(body.get("admin_password", ""))
        problem = auth.password_problem(password)
        if problem:
            raise HTTPError(400, problem)
        org_id = self.db.create_org(name, plan)
        self.db.run("UPDATE orgs SET email_to=? WHERE id=?", (json.dumps([email]), org_id))
        self.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (?,?,?,?,?,?)",
                    (org_id, email, text(body.get("admin_name", ""), "Nom", 0, 80), "admin",
                     auth.hash_password(password), time.time()))
        self.db.audit(user["id"], org_id, "org.create", name)
        return 201, {"id": org_id, "slug": self.db.org(org_id)["slug"]}

    def admin_update_org(self, req, user, org_id):
        org, body = self.db.org(int(org_id)), req.json()
        if not org:
            raise HTTPError(404, "Client introuvable.")
        plan = body.get("plan", org["plan"])
        if plan not in dbm.PLANS:
            raise HTTPError(400, "Plan inconnu.")
        name = text(body.get("name", org["name"]), "Nom du client", 2, 80)
        active = 1 if body.get("active", bool(org["active"])) else 0
        self.db.run("UPDATE orgs SET name=?, plan=?, active=? WHERE id=?", (name, plan, active, org["id"]))
        if not active:
            self.db.run("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE org_id=?)", (org["id"],))
        self.db.audit(user["id"], org["id"], "org.update", f"{plan} {'actif' if active else 'suspendu'}")
        return {"ok": True}

    def admin_delete_org(self, req, user, org_id):
        org = self.db.org(int(org_id))
        if not org:
            raise HTTPError(404, "Client introuvable.")
        if req.query.get("confirm") != org["slug"]:
            raise HTTPError(400, "Confirme la suppression avec l'identifiant du client.")
        self.forget_history(self.db.monitors(org["id"]))
        self.db.run("DELETE FROM orgs WHERE id=?", (org["id"],))
        self.db.audit(user["id"], None, "org.delete", org["name"])
        return 204, None

    def admin_reset_password(self, req, user, user_id):
        password = str(req.json().get("password", ""))
        problem = auth.password_problem(password)
        if problem:
            raise HTTPError(400, problem)
        target = self.db.one("SELECT * FROM users WHERE id=?", (int(user_id),))
        if not target:
            raise HTTPError(404, "Utilisateur introuvable.")
        self.db.run("UPDATE users SET password=? WHERE id=?", (auth.hash_password(password), target["id"]))
        self.db.run("DELETE FROM sessions WHERE user_id=?", (target["id"],))
        self.db.audit(user["id"], target["org_id"], "user.reset_password", target["email"])
        return {"ok": True}

    def admin_audit(self, req, user):
        return {"events": self.db.all(
            "SELECT a.*, u.email, o.name AS org FROM audit a LEFT JOIN users u ON u.id=a.user_id "
            "LEFT JOIN orgs o ON o.id=a.org_id ORDER BY a.ts DESC LIMIT 200")}

    def personas(self):
        with open(os.path.join(ROOT, "personas.json"), encoding="utf-8") as f:
            return json.load(f)

    def admin_tests(self, req, user):
        personas = [{"id": p["id"], "platform": p["platform"], "locale": p["locale"], "device": p["device"].get("name") or
                     p["device"].get("simulator"), "goal": p["goal"]} for p in self.personas()]
        local = self.db.all("SELECT t.*, o.name AS org FROM test_runs t LEFT JOIN orgs o ON o.id=t.org_id "
                            "ORDER BY t.ts DESC LIMIT 50")
        for t in local:
            t["inputs"] = json.loads(t["inputs"])
        try:
            runs, error = github.runs(self.env), ""
        except github.GitHubError as e:
            runs, error = [], str(e)
        return {"personas": personas, "launched": local, "runs": runs, "github_error": error,
                "repo": github.settings(self.env)[1]}

    def admin_start_test(self, req, user):
        body = req.json()
        known = {p["id"]: p["platform"] for p in self.personas()}
        inputs = {}
        for platform in ("android", "ios", "web"):
            chosen = [str(x) for x in body.get(platform, [])]
            wrong = [x for x in chosen if known.get(x) != platform]
            if wrong:
                raise HTTPError(400, f"Persona inconnu pour {platform} : {wrong[0]}")
            inputs[f"{platform}_personas"] = ",".join(chosen) or "none"
        if all(v == "none" for v in inputs.values()):
            raise HTTPError(400, "Choisis au moins un persona.")
        web_url = str(body.get("web_url", "")).strip()
        if inputs["web_personas"] != "none" and not web_url.startswith(("http://", "https://")):
            raise HTTPError(400, "Les personas web ont besoin d'une adresse https://.")
        brief = body.get("brief", "AGENT_BRIEF.md")
        if brief not in ("AGENT_BRIEF.md", "briefs/fr.md", "briefs/improve.md"):
            raise HTTPError(400, "Brief inconnu.")
        inputs.update(web_url=web_url, brief=brief, source_repo=str(body.get("source_repo", "")).strip(),
                      app_id=str(body.get("app_id", "")).strip())
        org_id = body.get("org_id")
        try:
            sent = github.dispatch(inputs, self.env)
        except github.GitHubError as e:
            raise HTTPError(502, str(e))
        self.db.run("INSERT INTO test_runs (org_id, user_id, ts, inputs) VALUES (?,?,?,?)",
                    (int(org_id) if str(org_id or "").isdigit() else None, user["id"], time.time(), json.dumps(sent)))
        self.db.audit(user["id"], None, "test.start", json.dumps(sent)[:400])
        return 201, {"ok": True, "inputs": sent}


def application_from_env():
    return App(os.environ.get("WEBAPP_DB", "data/app.db"))


class _Lazy:
    """gunicorn webapp.server:application"""
    app = None

    def __call__(self, environ, start_response):
        if _Lazy.app is None:
            _Lazy.app = application_from_env()
        return _Lazy.app(environ, start_response)


application = _Lazy()
