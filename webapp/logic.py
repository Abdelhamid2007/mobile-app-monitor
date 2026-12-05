"""Business logic tests in the web app: suites (a profile of the client's shop and the tests to
play), runs (on demand, at a release through a webhook, every week, before a traffic peak, or
continuously for the read tests), the client's written agreements, and load tests driven by the
platform team. Mixed into server.App; run_due() is called by the scheduler.

Rules (logictests/policy.py): the write tests (concurrency, idempotency, outage, integrity) run
only on staging, only on demand or at a release, only while the client's agreement is valid. Only
a client administrator gives an agreement; the platform team cannot give it for the client.

Env:
  LOGIC_ALLOW_PRIVATE=1   lets a profile point to a private or local address (tests, self-hosting)
  LOGIC_SCREENSHOTS=0     no screens in the reports, even with Playwright installed
  K6_BIN                  path to k6, for load tests (otherwise looked up in PATH)
"""
import hashlib
import ipaddress
import json
import secrets as pysecrets
import socket
import threading
import time
from urllib.parse import urlparse

from logictests import browser as lbrowser
from logictests import engine, load, policy, templates

from . import db as dbm
from .errors import HTTPError, number, text

DAY = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS logic_suites (
  id INTEGER PRIMARY KEY,
  org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  platform TEXT NOT NULL DEFAULT 'custom',
  profile TEXT NOT NULL,
  secrets TEXT NOT NULL DEFAULT '{}',
  tests TEXT NOT NULL,
  continuous_minutes INTEGER NOT NULL DEFAULT 0,
  next_continuous REAL,
  weekly_active INTEGER NOT NULL DEFAULT 0,
  weekly_day INTEGER NOT NULL DEFAULT 0,
  weekly_hour INTEGER NOT NULL DEFAULT 6,
  next_weekly REAL,
  peaks TEXT NOT NULL DEFAULT '[]',
  peak_hours_before INTEGER NOT NULL DEFAULT 24,
  ci_token TEXT,
  created REAL NOT NULL,
  created_by INTEGER
);
CREATE TABLE IF NOT EXISTS logic_consents (
  id INTEGER PRIMARY KEY,
  suite_id INTEGER NOT NULL REFERENCES logic_suites(id) ON DELETE CASCADE,
  org_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  signer_name TEXT NOT NULL,
  user_id INTEGER NOT NULL,
  text TEXT NOT NULL,
  details TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL,
  expires REAL NOT NULL,
  revoked REAL,
  ip TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS logic_runs (
  id INTEGER PRIMARY KEY,
  suite_id INTEGER NOT NULL REFERENCES logic_suites(id) ON DELETE CASCADE,
  org_id INTEGER NOT NULL,
  trigger TEXT NOT NULL,
  environment TEXT NOT NULL,
  status TEXT NOT NULL,
  plan TEXT NOT NULL,
  results TEXT NOT NULL DEFAULT '[]',
  label TEXT NOT NULL DEFAULT '',
  user_id INTEGER,
  created REAL NOT NULL,
  started REAL,
  finished REAL
);
CREATE TABLE IF NOT EXISTS logic_loads (
  id INTEGER PRIMARY KEY,
  suite_id INTEGER NOT NULL REFERENCES logic_suites(id) ON DELETE CASCADE,
  org_id INTEGER NOT NULL,
  consent_id INTEGER,
  params TEXT NOT NULL,
  status TEXT NOT NULL,
  result TEXT NOT NULL DEFAULT '{}',
  user_id INTEGER,
  created REAL NOT NULL,
  finished REAL
);
CREATE INDEX IF NOT EXISTS logic_runs_suite ON logic_runs (suite_id, created);
"""
WORKERS = threading.BoundedSemaphore(2)   # suites played at the same time, all clients together
BUSY = ("queued", "running")


def init(db):
    db.conn().executescript(SCHEMA)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def target_problem(profile, env):
    """'' when every address of the profile is public; the tests never aim at the platform's own
    network (cloud metadata, local services) unless LOGIC_ALLOW_PRIVATE=1."""
    if env.get("LOGIC_ALLOW_PRIVATE") == "1":
        return ""
    urls = [profile.get("base_url", "")] + [a.get("path", "") for a in (profile.get("actions") or {}).values()
                                            if str(a.get("path", "")).startswith(("http://", "https://"))]
    for url in urls:
        host = urlparse(url).hostname
        if not host:
            return f"adresse invalide : {url}"
        try:
            addresses = {i[4][0] for i in socket.getaddrinfo(host, None)}
        except OSError:
            return f"adresse introuvable : {host}"
        for a in addresses:
            ip = ipaddress.ip_address(a.split("%")[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return f"{host} pointe vers une adresse privée ({a}) : refusé"
    return ""


def active_consent(db, suite_id, kind, now=None):
    now = time.time() if now is None else now
    c = db.one("SELECT * FROM logic_consents WHERE suite_id=? AND kind=? AND revoked IS NULL AND expires>? "
               "ORDER BY created DESC LIMIT 1", (suite_id, kind, now))
    if c:
        c["details"] = json.loads(c["details"])
    return c


def start_run(db, env, suite, trigger, user_id=None, tests=None, label="", sync=False):
    """Records a run and plays it in the background (or right away with sync). Returns its id."""
    if db.one(f"SELECT 1 FROM logic_runs WHERE suite_id=? AND status IN {BUSY}", (suite["id"],)):
        raise HTTPError(409, "Une exécution de cette suite est déjà en cours.")
    profile = json.loads(suite["profile"])
    selected = [t for t in (tests or json.loads(suite["tests"])) if t in policy.IDS]
    if trigger == "continuous":
        selected = policy.allowed_continuous(selected)
    if not selected:
        raise HTTPError(400, "Aucun test à lancer.")
    consent_ok = bool(active_consent(db, suite["id"], "staging"))
    plan = policy.plan(profile["environment"], selected, trigger, consent_ok)
    rid = db.run("INSERT INTO logic_runs (suite_id, org_id, trigger, environment, status, plan, label, user_id, created) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", (suite["id"], suite["org_id"], trigger, profile["environment"], "queued",
                                                 json.dumps(plan), label[:120], user_id, time.time()))
    if sync:
        execute(db.path, rid, env)
    else:
        threading.Thread(target=execute, args=(db.path, rid, env), name=f"logic-{rid}", daemon=True).start()
    return rid


def execute(db_path, run_id, env):
    db = dbm.DB(db_path)
    row = db.one("SELECT r.*, s.profile, s.secrets FROM logic_runs r JOIN logic_suites s ON s.id=r.suite_id WHERE r.id=?", (run_id,))
    if not row:
        return
    with WORKERS:
        db.run("UPDATE logic_runs SET status='running', started=? WHERE id=?", (time.time(), run_id))
        results = []
        try:
            profile = json.loads(row["profile"])
            problem = target_problem(profile, env)
            if problem:
                raise ValueError(problem)
            secrets = json.loads(row["secrets"])
            shots = env.get("LOGIC_SCREENSHOTS", "1") == "1" and lbrowser.available()
            browser = lbrowser.Browser() if shots else None

            def keep(result):
                results.append(result)
                db.run("UPDATE logic_runs SET results=? WHERE id=?", (json.dumps(results, ensure_ascii=False), run_id))
            engine.run_suite(profile, [tuple(p) for p in json.loads(row["plan"])], secrets, browser, on_result=keep)
            status = engine.verdict(results)
        except Exception as e:   # the profile points nowhere, a bug: the run says so, the server lives on
            results.append({"id": "_", "label": "Exécution", "status": "error", "summary": str(e)[:300], "checks": [],
                            "evidence": [], "shots": [], "orders": [], "ms": 0, "mode": None, "goal": ""})
            status = "error"
        db.run("UPDATE logic_runs SET status=?, results=?, finished=? WHERE id=?",
               (status, json.dumps(results, ensure_ascii=False), time.time(), run_id))


def next_weekly(day, hour, after):
    from .ops import next_run
    return next_run("weekly", hour, 0, day, after)


def run_due(db, env, now=None, sync=False):
    """Starts the runs whose time has come: continuous, weekly, before a peak. Returns how many."""
    now = time.time() if now is None else now
    started = 0
    rows = db.all("SELECT s.* FROM logic_suites s JOIN orgs o ON o.id=s.org_id WHERE o.active=1")
    for s in rows:
        peaks = json.loads(s["peaks"])
        peak = next((p for p in peaks if not p.get("done") and p["at"] - s["peak_hours_before"] * 3600 <= now < p["at"]), None)
        if peak:   # one run at a time per suite: the others come back at the next round
            peak["done"] = True
            due = ("peak", peak.get("label", ""), "peaks=?", json.dumps(peaks, ensure_ascii=False))
        elif s["weekly_active"] and (s["next_weekly"] or 0) <= now:
            due = ("weekly", "", "next_weekly=?", next_weekly(s["weekly_day"], s["weekly_hour"], now))
        elif s["continuous_minutes"] and (s["next_continuous"] or 0) <= now:
            due = ("continuous", "", "next_continuous=?", now + s["continuous_minutes"] * 60)
        else:
            continue
        try:
            start_run(db, env, s, due[0], None, None, due[1], sync)
            started += 1
        except HTTPError:   # a run of this suite is still going: try again next round
            continue
        db.run(f"UPDATE logic_suites SET {due[2]} WHERE id=?", (due[3], s["id"]))
    return started


def run_load(db_path, load_id, env):
    db = dbm.DB(db_path)
    row = db.one("SELECT * FROM logic_loads WHERE id=?", (load_id,))
    with WORKERS:
        db.run("UPDATE logic_loads SET status='running' WHERE id=?", (load_id,))
        result = load.run(json.loads(row["params"]), env.get("K6_BIN"))
        db.run("UPDATE logic_loads SET status=?, result=?, finished=? WHERE id=?",
               ("passed" if result.get("ok") else "error" if result.get("error") else "failed",
                json.dumps(result, ensure_ascii=False), time.time(), load_id))


class Logic:
    """Handlers; self is the server.App."""

    def logic_routes(self, R):
        init(self.db)
        self.logic_sync = self.env.get("LOGIC_SYNC") == "1"
        R("GET", r"/api/logic/catalog", self.logic_catalog)
        R("GET", r"/api/logic/suites", self.logic_suites)
        R("POST", r"/api/logic/suites", self.logic_create, admin=True)
        R("GET", r"/api/logic/suites/(\d+)", self.logic_suite)
        R("PUT", r"/api/logic/suites/(\d+)", self.logic_update, admin=True)
        R("DELETE", r"/api/logic/suites/(\d+)", self.logic_delete, admin=True)
        R("PUT", r"/api/logic/suites/(\d+)/planning", self.logic_planning, admin=True)
        R("POST", r"/api/logic/suites/(\d+)/run", self.logic_run, admin=True)
        R("POST", r"/api/logic/suites/(\d+)/ci-token", self.logic_ci_token, admin=True)
        R("POST", r"/api/logic/suites/(\d+)/consents", self.logic_consent, admin=True)
        R("DELETE", r"/api/logic/suites/(\d+)/consents/(\d+)", self.logic_revoke, admin=True)
        R("GET", r"/api/logic/runs/(\d+)", self.logic_run_detail)
        R("POST", r"/api/logic/hooks/release", self.logic_release_hook, public=True)
        R("GET", r"/api/logic/suites/(\d+)/load-script", self.logic_load_script, staff=True, raw=True)
        R("POST", r"/api/logic/suites/(\d+)/load", self.logic_load, staff=True)

    # Helpers
    def own_suite(self, org, suite_id):
        s = self.db.one("SELECT * FROM logic_suites WHERE id=? AND org_id=?", (int(suite_id), org["id"]))
        if not s:
            raise HTTPError(404, "Suite introuvable.")
        return s

    def clean_profile(self, value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                raise HTTPError(400, "Le profil n'est pas un JSON valide.")
        try:
            return templates.validate(value)
        except ValueError as e:
            raise HTTPError(400, f"Profil invalide : {e}.")

    def clean_tests(self, value):
        tests = [t for t in (value or []) if t in policy.IDS]
        if not tests:
            raise HTTPError(400, "Choisis au moins un test.")
        return tests

    def run_view(self, r, full=False):
        results = json.loads(r["results"])
        view = {k: r[k] for k in ("id", "suite_id", "trigger", "environment", "status", "label", "created", "started", "finished")}
        view["counts"] = {s: sum(1 for x in results if x["status"] == s) for s in ("passed", "failed", "error", "skipped")}
        view["planned"] = len(json.loads(r["plan"]))
        if full:
            view["results"] = results
        else:
            view["results"] = [{k: x.get(k) for k in ("id", "label", "status", "summary", "mode")} for x in results]
        return view

    def consent_view(self, c):
        return {k: c[k] for k in ("id", "kind", "signer_name", "text", "created", "expires", "revoked")} | \
            {"details": json.loads(c["details"]) if isinstance(c["details"], str) else c["details"]}

    def suite_view(self, s, detail=False):
        profile = json.loads(s["profile"])
        stored = json.loads(s["secrets"])
        runs = self.db.all("SELECT * FROM logic_runs WHERE suite_id=? ORDER BY created DESC LIMIT ?", (s["id"], 30 if detail else 1))
        consent = active_consent(self.db, s["id"], "staging")
        view = {"id": s["id"], "name": s["name"], "platform": s["platform"], "environment": profile["environment"],
                "base_url": profile["base_url"], "tests": json.loads(s["tests"]),
                "planning": {"continuous_minutes": s["continuous_minutes"], "next_continuous": s["next_continuous"],
                             "weekly_active": bool(s["weekly_active"]), "weekly_day": s["weekly_day"], "weekly_hour": s["weekly_hour"],
                             "next_weekly": s["next_weekly"], "peaks": json.loads(s["peaks"]), "peak_hours_before": s["peak_hours_before"],
                             "ci_token": bool(s["ci_token"])},
                "consent": self.consent_view(consent) if consent else None,
                "last_run": self.run_view(runs[0]) if runs else None,
                "coverage": templates.coverage(profile)}
        if detail:
            view["profile"] = profile
            view["secrets"] = {name: name in stored for name in templates.secrets_used(profile)}
            view["runs"] = [self.run_view(r) for r in runs]
            latest = {}
            for r in runs:
                for x in json.loads(r["results"]):
                    if x["id"] in policy.IDS and x["id"] not in latest and x["status"] != "skipped":
                        latest[x["id"]] = {"status": x["status"], "summary": x["summary"], "run_id": r["id"], "at": r["created"]}
            view["latest"] = latest
            view["consents"] = [self.consent_view(c) for c in self.db.all(
                "SELECT * FROM logic_consents WHERE suite_id=? ORDER BY created DESC LIMIT 20", (s["id"],))]
            load_consent = active_consent(self.db, s["id"], "load")
            view["load_consent"] = self.consent_view(load_consent) if load_consent else None
            view["loads"] = [dict(l, params=json.loads(l["params"]), result=json.loads(l["result"])) for l in self.db.all(
                "SELECT * FROM logic_loads WHERE suite_id=? ORDER BY created DESC LIMIT 10", (s["id"],))]
        return view

    # Catalog and suites
    def logic_catalog(self, req, user):
        return {"tests": policy.TESTS, "triggers": policy.TRIGGERS, "consent_days": policy.CONSENT_DAYS,
                "consent_text": policy.CONSENT_TEXT,
                "templates": [{"id": k, "label": v["label"], "notes": v["profile"].get("notes", ""), "profile": templates.template(k)}
                              for k, v in templates.TEMPLATES.items()],
                "load_limits": {"max_vus": load.MAX_VUS, "max_duration_min": load.MAX_DURATION_S // 60}}

    def logic_suites(self, req, user):
        org = self.scope(req, user)
        return {"suites": [self.suite_view(s) for s in self.db.all(
            "SELECT * FROM logic_suites WHERE org_id=? ORDER BY name COLLATE NOCASE", (org["id"],))]}

    def logic_create(self, req, user):
        org, body = self.scope(req, user), req.json()
        if self.db.one("SELECT COUNT(*) AS n FROM logic_suites WHERE org_id=?", (org["id"],))["n"] >= 20:
            raise HTTPError(409, "20 suites au plus par client.")
        if body.get("profile"):
            profile = self.clean_profile(body["profile"])
        else:
            try:
                profile = templates.template(body.get("template", "custom"))
            except KeyError:
                raise HTTPError(400, "Modèle inconnu.")
            if body.get("base_url"):
                profile["base_url"] = text(body["base_url"], "Adresse", 8, 300)
            if body.get("environment") in policy.ENVIRONMENTS:
                profile["environment"] = body["environment"]
            profile = self.clean_profile(profile)
        tests = self.clean_tests(body.get("tests") or policy.IDS)
        sid = self.db.run("INSERT INTO logic_suites (org_id, name, platform, profile, tests, created, created_by) VALUES (?,?,?,?,?,?,?)",
                          (org["id"], text(body.get("name"), "Nom", 2, 80), profile.get("platform", "custom"),
                           json.dumps(profile, ensure_ascii=False), json.dumps(tests), time.time(), user["id"]))
        self.db.audit(user["id"], org["id"], "logic.suite.create", f"{sid} {profile['environment']} {profile['base_url']}")
        return 201, self.suite_view(self.own_suite(org, sid), detail=True)

    def logic_suite(self, req, user, sid):
        org = self.scope(req, user)
        return self.suite_view(self.own_suite(org, sid), detail=True)

    def logic_update(self, req, user, sid):
        org, body = self.scope(req, user), req.json()
        s = self.own_suite(org, sid)
        profile = self.clean_profile(body["profile"]) if "profile" in body else json.loads(s["profile"])
        old = json.loads(s["profile"])
        stored = json.loads(s["secrets"])
        for name, value in (body.get("secrets") or {}).items():   # "" keeps, null removes, text replaces
            if value is None:
                stored.pop(name, None)
            elif str(value) != "":
                if len(str(value)) > 2000:
                    raise HTTPError(400, f"Secret {name} trop long.")
                stored[str(name)] = str(value)
        stored = {k: v for k, v in stored.items() if k in templates.secrets_used(profile)}
        tests = self.clean_tests(body["tests"]) if "tests" in body else json.loads(s["tests"])
        name = text(body.get("name", s["name"]), "Nom", 2, 80)
        moved = urlparse(old["base_url"]).hostname != urlparse(profile["base_url"]).hostname or old["environment"] != profile["environment"]
        self.db.run("UPDATE logic_suites SET name=?, platform=?, profile=?, secrets=?, tests=? WHERE id=?",
                    (name, profile.get("platform", "custom"), json.dumps(profile, ensure_ascii=False), json.dumps(stored), json.dumps(tests), s["id"]))
        if moved:   # an agreement covers one address and one environment
            self.db.run("UPDATE logic_consents SET revoked=? WHERE suite_id=? AND revoked IS NULL", (time.time(), s["id"]))
        self.db.audit(user["id"], org["id"], "logic.suite.update", f"{s['id']} {name}" + (" (accords révoqués)" if moved else ""))
        return self.suite_view(self.own_suite(org, sid), detail=True)

    def logic_delete(self, req, user, sid):
        org = self.scope(req, user)
        s = self.own_suite(org, sid)
        self.db.run("DELETE FROM logic_suites WHERE id=?", (s["id"],))
        self.db.audit(user["id"], org["id"], "logic.suite.delete", f"{s['id']} {s['name']}")
        return 204, None

    def logic_planning(self, req, user, sid):
        org, body = self.scope(req, user), req.json()
        s = self.own_suite(org, sid)
        minutes = int(number(body.get("continuous_minutes", 0), "Intervalle continu", 0, 60))
        if minutes and minutes < 15:
            raise HTTPError(400, "En continu : toutes les 15 à 60 minutes.")
        if minutes and not set(json.loads(s["tests"])) & set(policy.READ):
            raise HTTPError(400, "En continu, seuls Autorisation, Isolation et Transitions sont joués : coche au moins l'un d'eux.")
        day = int(number(body.get("weekly_day", 0), "Jour", 0, 6))
        hour = int(number(body.get("weekly_hour", 6), "Heure", 0, 23))
        weekly = bool(body.get("weekly_active"))
        before = int(number(body.get("peak_hours_before", 24), "Heures avant le pic", 1, 168))
        peaks, now = [], time.time()
        old = {p["at"]: p for p in json.loads(s["peaks"])}
        for p in body.get("peaks") or []:
            at = number(p.get("at"), "Date du pic", now - 30 * DAY, now + 400 * DAY)
            peaks.append({"at": at, "label": text(p.get("label", ""), "Nom du pic", 0, 60), "done": bool(old.get(at, {}).get("done"))})
        if len(peaks) > 20:
            raise HTTPError(400, "20 pics au plus.")
        self.db.run("UPDATE logic_suites SET continuous_minutes=?, next_continuous=?, weekly_active=?, weekly_day=?, weekly_hour=?, "
                    "next_weekly=?, peaks=?, peak_hours_before=? WHERE id=?",
                    (minutes, now if minutes else None, int(weekly), day, hour, next_weekly(day, hour, now) if weekly else None,
                     json.dumps(sorted(peaks, key=lambda p: p["at"]), ensure_ascii=False), before, s["id"]))
        self.db.audit(user["id"], org["id"], "logic.planning", f"{s['id']} continu={minutes} hebdo={int(weekly)} pics={len(peaks)}")
        return self.suite_view(self.own_suite(org, sid), detail=True)

    # Runs
    def logic_run(self, req, user, sid):
        org, body = self.scope(req, user), req.json()
        s = self.own_suite(org, sid)
        tests = self.clean_tests(body.get("tests") or json.loads(s["tests"]))
        profile = json.loads(s["profile"])
        writes = [t for t in tests if t in policy.WRITE]
        if writes and profile["environment"] == "staging" and active_consent(self.db, s["id"], "staging") and not body.get("confirm"):
            raise HTTPError(409, "Ces tests créent des commandes et modifient le stock de la pré-production : confirme le lancement.")
        problem = target_problem(profile, self.env)
        if problem:
            raise HTTPError(400, f"Cible refusée : {problem}.")
        rid = start_run(self.db, self.env, s, "manual", user["id"], tests, text(body.get("label", ""), "Libellé", 0, 120), self.logic_sync)
        self.db.audit(user["id"], org["id"], "logic.run", f"suite {s['id']} run {rid} {','.join(tests)}")
        return 201, self.run_view(self.db.one("SELECT * FROM logic_runs WHERE id=?", (rid,)))

    def logic_run_detail(self, req, user, rid):
        org = self.scope(req, user)
        r = self.db.one("SELECT * FROM logic_runs WHERE id=? AND org_id=?", (int(rid), org["id"]))
        if not r:
            raise HTTPError(404, "Exécution introuvable.")
        view = self.run_view(r, full=True)
        s = self.db.one("SELECT name, profile FROM logic_suites WHERE id=?", (r["suite_id"],))
        view["suite"] = {"id": r["suite_id"], "name": s["name"], "base_url": json.loads(s["profile"])["base_url"]}
        view["plan"] = json.loads(r["plan"])
        return view

    def logic_ci_token(self, req, user, sid):
        org = self.scope(req, user)
        s = self.own_suite(org, sid)
        token = "lgt_" + pysecrets.token_urlsafe(32)
        self.db.run("UPDATE logic_suites SET ci_token=? WHERE id=?", (token_hash(token), s["id"]))
        self.db.audit(user["id"], org["id"], "logic.ci_token", str(s["id"]))
        return {"token": token, "url": "/api/logic/hooks/release"}

    def logic_release_hook(self, req, _user):
        token = req.header("X-Logic-Token") or req.header("Authorization").replace("Bearer ", "")
        if not token.startswith("lgt_"):
            raise HTTPError(401, "Jeton de suite manquant.")
        key = f"hook|{req.client_ip()}"
        if self.throttle.blocked(key):
            raise HTTPError(429, "Trop d'essais.")
        s = self.db.one("SELECT s.* FROM logic_suites s JOIN orgs o ON o.id=s.org_id WHERE s.ci_token=? AND o.active=1",
                        (token_hash(token),))
        if not s:
            self.throttle.fail(key)
            raise HTTPError(401, "Jeton de suite inconnu.")
        body = req.json()
        version = text(body.get("version", ""), "Version", 0, 80)
        profile = json.loads(s["profile"])
        problem = target_problem(profile, self.env)
        if problem:
            raise HTTPError(400, f"Cible refusée : {problem}.")
        rid = start_run(self.db, self.env, s, "release", None, body.get("tests"), f"Release {version}".strip(), self.logic_sync)
        self.db.audit(None, s["org_id"], "logic.release", f"suite {s['id']} run {rid} {version}")
        r = self.db.one("SELECT * FROM logic_runs WHERE id=?", (rid,))
        return 201, {"run_id": rid, "status": r["status"], "planned": json.loads(r["plan"])}

    # Agreements
    def logic_consent(self, req, user, sid):
        org, body = self.scope(req, user), req.json()
        if user["role"] != "admin":
            raise HTTPError(403, "L'accord écrit doit être donné par un administrateur du client, pas par l'équipe de la plateforme.")
        s = self.own_suite(org, sid)
        profile = json.loads(s["profile"])
        kind = body.get("kind", "staging")
        signer = text(body.get("signer_name"), "Nom et fonction du signataire", 3, 120)
        if body.get("accept") is not True:
            raise HTTPError(400, "Coche la case d'acceptation pour donner ton accord.")
        now = time.time()
        if kind == "staging":
            if profile["environment"] != "staging":
                raise HTTPError(400, "Cet accord ne concerne que les suites sur l'environnement de pré-production (staging).")
            consent_text, details, expires = policy.CONSENT_TEXT.format(url=profile["base_url"]), {"base_url": profile["base_url"]}, \
                now + policy.CONSENT_DAYS * DAY
        elif kind == "load":
            max_vus = int(number(body.get("max_vus"), "Utilisateurs virtuels", 1, load.MAX_VUS))
            minutes = int(number(body.get("max_duration_min"), "Durée", 1, load.MAX_DURATION_S // 60))
            start = number(body.get("window_start"), "Début", now - DAY, now + 365 * DAY)
            end = number(body.get("window_end"), "Fin", start + 3600, start + 31 * DAY)
            details = {"base_url": profile["base_url"], "max_vus": max_vus, "max_duration_min": minutes,
                       "window_start": start, "window_end": end}
            consent_text = (f"J'autorise l'équipe mobile-app-monitor à envoyer un test de charge sur {profile['base_url']}, "
                            f"jusqu'à {max_vus} utilisateurs virtuels pendant au plus {minutes} min par test, entre les dates "
                            "indiquées. Je confirme être habilité à donner cet accord pour ce site et avoir prévenu mon hébergeur "
                            "si son contrat l'exige.")
            expires = end
        else:
            raise HTTPError(400, "Type d'accord inconnu.")
        cid = self.db.run("INSERT INTO logic_consents (suite_id, org_id, kind, signer_name, user_id, text, details, created, expires, ip) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)", (s["id"], org["id"], kind, signer, user["id"], consent_text,
                                                           json.dumps(details), now, expires, req.client_ip()))
        self.db.audit(user["id"], org["id"], f"logic.consent.{kind}", f"suite {s['id']} accord {cid} par {signer}")
        return 201, self.suite_view(self.own_suite(org, sid), detail=True)

    def logic_revoke(self, req, user, sid, cid):
        org = self.scope(req, user)
        s = self.own_suite(org, sid)
        c = self.db.one("SELECT * FROM logic_consents WHERE id=? AND suite_id=?", (int(cid), s["id"]))
        if not c:
            raise HTTPError(404, "Accord introuvable.")
        self.db.run("UPDATE logic_consents SET revoked=? WHERE id=?", (time.time(), c["id"]))
        self.db.audit(user["id"], org["id"], "logic.consent.revoke", f"suite {s['id']} accord {c['id']}")
        return self.suite_view(self.own_suite(org, sid), detail=True)

    # Load tests (platform team)
    def load_plan(self, req, s, params):
        try:
            return load.clean(params, json.loads(s["profile"])["base_url"])
        except load.LoadError as e:
            raise HTTPError(400, f"Test de charge : {e}.")

    def logic_load_script(self, req, user, sid):
        org = self.scope(req, user)
        s = self.own_suite(org, sid)
        params = dict(req.query)
        if "paths" in params:
            params["paths"] = params["paths"].split(",")
        plan = self.load_plan(req, s, params)
        return 200, [("Content-Type", "text/javascript; charset=utf-8"), ("Cache-Control", "no-store"),
                     ("Content-Disposition", f'attachment; filename="charge-suite-{s["id"]}.js"')], load.script(plan).encode()

    def logic_load(self, req, user, sid):
        org = self.scope(req, user)
        s = self.own_suite(org, sid)
        plan = self.load_plan(req, s, req.json())
        consent = active_consent(self.db, s["id"], "load")
        why = load.within_consent(plan, consent)
        if why:
            raise HTTPError(403, why)
        problem = target_problem(json.loads(s["profile"]), self.env)
        if problem:
            raise HTTPError(400, f"Cible refusée : {problem}.")
        if self.db.one(f"SELECT 1 FROM logic_loads WHERE status IN {BUSY}"):
            raise HTTPError(409, "Un test de charge est déjà en cours sur la plateforme.")
        lid = self.db.run("INSERT INTO logic_loads (suite_id, org_id, consent_id, params, status, user_id, created) VALUES (?,?,?,?,?,?,?)",
                          (s["id"], org["id"], consent["id"], json.dumps(plan), "queued", user["id"], time.time()))
        self.db.audit(user["id"], org["id"], "logic.load", f"suite {s['id']} {plan['vus']} VU {plan['duration_s']} s accord {consent['id']}")
        if self.logic_sync:
            run_load(self.db.path, lid, self.env)
        else:
            threading.Thread(target=run_load, args=(self.db.path, lid, self.env), daemon=True).start()
        row = self.db.one("SELECT * FROM logic_loads WHERE id=?", (lid,))
        return 201, dict(row, params=plan, result=json.loads(row["result"]))
