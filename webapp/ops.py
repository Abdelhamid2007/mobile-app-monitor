"""Running the platform from the web app: GitHub runners and runs of the AI testers, their
results (screens, findings, reports), scheduled campaigns, scenario tests on phone screens,
statistics and the platform team. Mixed into server.App."""
import calendar
import datetime
import json
import os
import re
import threading
import time

from monitor import journey as journeys

from . import auth, github, results, stats
from . import db as dbm
from .errors import HTTPError, number, text

DAY = 86400
BRIEFS = ("AGENT_BRIEF.md", "briefs/fr.md", "briefs/improve.md")
CADENCES = {"daily": "Tous les jours", "weekdays": "Du lundi au vendredi", "weekly": "Chaque semaine"}
TZ = "Africa/Casablanca"
# Phones and tablets a scenario can run on (Playwright's device names)
DEVICES = [
    {"name": "iPhone 15", "kind": "phone", "os": "iOS"},
    {"name": "iPhone 15 Pro Max", "kind": "phone", "os": "iOS"},
    {"name": "iPhone SE", "kind": "phone", "os": "iOS"},
    {"name": "Pixel 7", "kind": "phone", "os": "Android"},
    {"name": "Galaxy S24", "kind": "phone", "os": "Android"},
    {"name": "Galaxy S9+", "kind": "phone", "os": "Android"},
    {"name": "iPad Mini", "kind": "tablet", "os": "iPadOS"},
    {"name": "Galaxy Tab S4", "kind": "tablet", "os": "Android"},
    {"name": "Desktop Chrome", "kind": "desktop", "os": "Windows"},
]
DEVICE_NAMES = {d["name"] for d in DEVICES}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSERS = threading.BoundedSemaphore(2)   # scenario tests at the same time, all clients together


def load_personas():
    with open(os.path.join(ROOT, "personas.json"), encoding="utf-8") as f:
        return json.load(f)


def test_inputs(body, personas):
    """The workflow inputs of a campaign, checked: known personas, a web address for web ones,
    a known brief."""
    known = {p["id"]: p["platform"] for p in personas}
    inputs = {}
    for platform in ("android", "ios", "web"):
        chosen = [str(x) for x in body.get(platform) or []]
        wrong = [x for x in chosen if known.get(x) != platform]
        if wrong:
            raise HTTPError(400, f"Persona inconnu pour {platform} : {wrong[0]}")
        inputs[f"{platform}_personas"] = ",".join(chosen) or "none"
    if all(v == "none" for v in inputs.values()):
        raise HTTPError(400, "Choisis au moins un persona.")
    web_url = str(body.get("web_url") or "").strip()
    if inputs["web_personas"] != "none" and not web_url.startswith(("http://", "https://")):
        raise HTTPError(400, "Les personas web ont besoin d'une adresse https://.")
    brief = body.get("brief") or "AGENT_BRIEF.md"
    if brief not in BRIEFS:
        raise HTTPError(400, "Brief inconnu.")
    source = str(body.get("source_repo") or "").strip()
    if source and not re.match(r"^[\w.-]+/[\w.-]+$", source):
        raise HTTPError(400, "Dépôt source attendu au format owner/nom.")
    app_id = str(body.get("app_id") or "").strip()
    if app_id and not re.match(r"^[\w.-]+$", app_id):
        raise HTTPError(400, "Identifiant d'app invalide.")
    inputs.update(web_url=web_url, brief=brief, source_repo=source, app_id=app_id)
    return inputs


def launch(db, env, inputs, org_id=None, user_id=None, schedule_id=None):
    """Starts the agent-testers workflow and keeps a trace to link it to its run later."""
    sent = github.dispatch(inputs, env)
    db.run("INSERT INTO test_runs (org_id, user_id, ts, inputs, schedule_id) VALUES (?,?,?,?,?)",
           (org_id, user_id, time.time(), json.dumps(sent), schedule_id))
    return sent


def _ts(iso):
    try:
        return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def sync_runs(db, runs):
    """Keeps a copy of the runs GitHub listed and links each launch from the app to its run
    (the first workflow_dispatch run that starts within two minutes after it)."""
    for r in runs:
        created = _ts(r.get("created"))
        db.run("INSERT INTO runs (run_id, title, created, status, conclusion, url) VALUES (?,?,?,?,?,?) "
               "ON CONFLICT(run_id) DO UPDATE SET title=excluded.title, status=excluded.status, "
               "conclusion=excluded.conclusion, url=excluded.url",
               (r["id"], r.get("title") or "", created, r.get("status"), r.get("conclusion"), r.get("url")))
    linked = {x["run_id"] for x in db.all("SELECT run_id FROM test_runs WHERE run_id IS NOT NULL")}
    for t in db.all("SELECT * FROM test_runs WHERE run_id IS NULL AND ts > ? ORDER BY ts", (time.time() - 7 * DAY,)):
        for r in sorted(runs, key=lambda r: _ts(r.get("created")) or 0):
            created = _ts(r.get("created"))
            if r["id"] in linked or created is None or r.get("event") not in (None, "workflow_dispatch"):
                continue
            if t["ts"] - 10 <= created <= t["ts"] + 120:
                db.run("UPDATE test_runs SET run_id=?, run_url=? WHERE id=?", (r["id"], r.get("url"), t["id"]))
                if t["org_id"]:
                    db.run("UPDATE runs SET org_id=COALESCE(org_id, ?) WHERE run_id=?", (t["org_id"], r["id"]))
                linked.add(r["id"])
                break


def local_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(TZ)
    except Exception:   # no time zone database: UTC+1, Morocco outside Ramadan
        return datetime.timezone(datetime.timedelta(hours=1))


def next_run(cadence, hour, minute, weekday, after):
    """The next time a schedule fires, in Moroccan time, strictly after `after`."""
    tz = local_tz()
    now = datetime.datetime.fromtimestamp(after, tz)
    day = now.date()
    for i in range(0, 15):
        d = day + datetime.timedelta(days=i)
        if cadence == "weekdays" and d.weekday() >= 5:
            continue
        if cadence == "weekly" and d.weekday() != weekday:
            continue
        at = datetime.datetime(d.year, d.month, d.day, hour, minute, tzinfo=tz).timestamp()
        if at > after:
            return at
    raise ValueError(cadence)


def run_due_schedules(db, env, now=None):
    """Launches the campaigns whose time has come; called by the scheduler every round."""
    now = time.time() if now is None else now
    done = 0
    for s in db.all("SELECT s.* FROM schedules s LEFT JOIN orgs o ON o.id=s.org_id "
                    "WHERE s.active=1 AND s.next_run<=? AND (s.org_id IS NULL OR o.active=1)", (now,)):
        error = ""
        try:
            launch(db, env, json.loads(s["inputs"]), s["org_id"], s["created_by"], s["id"])
            done += 1
        except github.GitHubError as e:
            error = str(e)
        db.run("UPDATE schedules SET last_run=?, last_error=?, next_run=? WHERE id=?",
               (now, error, next_run(s["cadence"], s["hour"], s["minute"], s["weekday"], now), s["id"]))
    return done


class Ops:
    """Handlers; self is the server.App."""

    def ops_routes(self, R):
        R("GET", r"/api/devices", self.devices)
        R("POST", r"/api/monitors/test", self.test_scenario, admin=True)
        R("GET", r"/api/stats", self.org_stats)
        # AI tests: the platform team runs them, a client reads the ones about its app
        R("GET", r"/api/runs", self.list_runs)
        R("GET", r"/api/runs/stats", self.runs_stats, staff=True)
        R("GET", r"/api/runs/(\d+)", self.get_run)
        R("GET", r"/api/runs/(\d+)/file", self.run_file, raw=True)
        R("POST", r"/api/runs/(\d+)/collect", self.collect_run, staff=True)
        R("POST", r"/api/runs/(\d+)/cancel", self.cancel_run, staff=True)
        R("POST", r"/api/runs/(\d+)/rerun", self.rerun_run, staff=True)
        R("PUT", r"/api/runs/(\d+)/org", self.assign_run, staff=True)
        R("GET", r"/api/ops/runners", self.runners, staff=True)
        R("GET", r"/api/ops/schedules", self.list_schedules, staff=True)
        R("POST", r"/api/ops/schedules", self.create_schedule, staff=True)
        R("PUT", r"/api/ops/schedules/(\d+)", self.update_schedule, staff=True)
        R("DELETE", r"/api/ops/schedules/(\d+)", self.delete_schedule, staff=True)
        R("POST", r"/api/ops/schedules/(\d+)/run", self.run_schedule, staff=True)
        R("GET", r"/api/admin/staff", self.list_staff, owner=True)
        R("POST", r"/api/admin/staff", self.add_staff, owner=True)
        R("DELETE", r"/api/admin/staff/(\d+)", self.remove_staff, owner=True)

    @property
    def runs_dir(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.db_path)), "runs")

    def personas(self):
        return load_personas()

    # Scenarios
    def devices(self, req, user):
        return {"devices": DEVICES}

    def play_journey(self, data, screenshot=None):
        if data.get("device") and data["device"] not in DEVICE_NAMES:
            raise HTTPError(400, "Appareil inconnu.")
        if not BROWSERS.acquire(timeout=60):
            raise HTTPError(429, "Trop de tests de scénario en cours. Réessaie dans une minute.")
        try:
            return journeys.run(data, screenshot=screenshot, shots=True)
        except Exception as e:   # no browser on the server, or it crashed
            first = (str(e).strip().splitlines() or [type(e).__name__])[0][:200]
            raise HTTPError(503, f"Navigateur indisponible sur le serveur : {first}")
        finally:
            BROWSERS.release()

    def test_scenario(self, req, user):
        """Plays a scenario from the editor, without saving it, and returns each screen."""
        org = self.scope(req, user)
        m = self.clean_monitor(req.json(), org, check_limits=False)
        if m["type"] != "journey":
            raise HTTPError(400, "Seuls les scénarios se testent ici ; un site se vérifie après l'ajout.")
        r = self.play_journey(json.loads(m["journey"]))
        self.db.audit(user["id"], org["id"], "scenario.test", m["name"])
        return r

    def org_stats(self, req, user):
        org = self.scope(req, user)
        days = int(number(req.query.get("days", 30), "Période", 1, 90))
        return stats.org_stats(self.store(), self.db.monitors(org["id"]), days)

    # Runs
    def run_access(self, user, run_id):
        row = self.db.one("SELECT r.*, o.name AS org FROM runs r LEFT JOIN orgs o ON o.id=r.org_id WHERE r.run_id=?",
                          (int(run_id),))
        if user["role"] in dbm.STAFF:
            return row
        if not row or row["org_id"] != user["org_id"]:
            raise HTTPError(404, "Exécution introuvable.")
        return row

    def refresh_runs(self):
        try:
            runs = github.runs(self.env, limit=50)
        except github.GitHubError as e:
            return [], str(e)
        sync_runs(self.db, runs)
        return runs, ""

    def run_summary(self, row):
        res = json.loads(row["results"]) if row.get("results") else []
        scores = [p["score"] for p in res if p.get("score") is not None]
        sev = {s: sum(1 for p in res for i in p["issues"] if i["severity"] == s) for s in results.SEVERITIES}
        return {"run_id": row["run_id"], "title": row["title"], "created": row["created"], "status": row["status"],
                "conclusion": row["conclusion"], "url": row["url"], "org_id": row["org_id"], "org": row.get("org"),
                "collected": row["collected"], "personas": len(res),
                "score": round(sum(scores) / len(scores), 1) if scores else None, "issues": sev}

    def list_runs(self, req, user):
        error = ""
        if user["role"] in dbm.STAFF:
            _, error = self.refresh_runs()
            rows = self.db.all("SELECT r.*, o.name AS org FROM runs r LEFT JOIN orgs o ON o.id=r.org_id "
                               "ORDER BY r.created DESC LIMIT 100")
        else:
            rows = self.db.all("SELECT r.*, o.name AS org FROM runs r LEFT JOIN orgs o ON o.id=r.org_id "
                               "WHERE r.org_id=? ORDER BY r.created DESC LIMIT 100", (user["org_id"],))
        launches = self.db.all("SELECT t.*, o.name AS org, s.name AS schedule FROM test_runs t "
                               "LEFT JOIN orgs o ON o.id=t.org_id LEFT JOIN schedules s ON s.id=t.schedule_id "
                               "ORDER BY t.ts DESC LIMIT 30") if user["role"] in dbm.STAFF else []
        for t in launches:
            t["inputs"] = json.loads(t["inputs"])
        return {"runs": [self.run_summary(r) for r in rows], "launches": launches, "github_error": error,
                "repo": github.settings(self.env)[1], "can_read_results": bool(self.env.get("RESULTS_PRIVATE_KEY"))}

    def get_run(self, req, user, run_id):
        row = self.run_access(user, run_id)
        out = {"run": None, "jobs": [], "results": [], "github_error": ""}
        if user["role"] in dbm.STAFF:
            try:
                run = github.run(run_id, self.env)
                sync_runs(self.db, [run])
                out["jobs"] = github.jobs(run_id, self.env)
                row = self.run_access(user, run_id)
            except github.GitHubError as e:
                out["github_error"] = str(e)
            launch_row = self.db.one("SELECT inputs FROM test_runs WHERE run_id=?", (int(run_id),))
            out["inputs"] = json.loads(launch_row["inputs"]) if launch_row else None
        if not row:
            raise HTTPError(404, "Exécution introuvable.")
        out["run"] = self.run_summary(row)
        out["results"] = json.loads(row["results"]) if row.get("results") else []
        return out

    def run_file(self, req, user, run_id):
        self.run_access(user, run_id)
        q = req.query
        path = results.file_path(os.path.join(self.runs_dir, str(int(run_id))), q.get("artifact", ""),
                                 q.get("persona", ""), q.get("name", ""))
        if not path:
            raise HTTPError(404, "Fichier introuvable.")
        with open(path, "rb") as f:
            body = f.read()
        ctype = {"png": "image/png", "mp4": "video/mp4", "webm": "video/webm", "md": "text/plain; charset=utf-8"}[
            path.rsplit(".", 1)[1]]
        return 200, [("Content-Type", ctype), ("Cache-Control", "private, max-age=3600")], body

    def collect_run(self, req, user, run_id):
        try:
            names = results.collect(run_id, self.runs_dir, self.env)
        except (results.ResultsError, github.GitHubError) as e:
            raise HTTPError(502 if isinstance(e, github.GitHubError) else 400, str(e))
        index = results.index(os.path.join(self.runs_dir, str(int(run_id))), self.personas())
        self.db.run("INSERT INTO runs (run_id, collected, results) VALUES (?,?,?) ON CONFLICT(run_id) DO UPDATE SET "
                    "collected=excluded.collected, results=excluded.results", (int(run_id), time.time(), json.dumps(index)))
        self.db.audit(user["id"], None, "run.collect", f"{run_id} {','.join(names)}"[:400])
        return {"artifacts": names, "results": index}

    def cancel_run(self, req, user, run_id):
        self.github_action(github.cancel, run_id)
        self.db.audit(user["id"], None, "run.cancel", str(run_id))
        return {"ok": True}

    def rerun_run(self, req, user, run_id):
        self.github_action(github.rerun_failed, run_id)
        self.db.audit(user["id"], None, "run.rerun", str(run_id))
        return {"ok": True}

    def github_action(self, fn, run_id):
        try:
            fn(run_id, self.env)
        except github.GitHubError as e:
            raise HTTPError(502, str(e))

    def assign_run(self, req, user, run_id):
        org_id = req.json().get("org_id")
        if org_id is not None and not self.db.org(int(org_id)):
            raise HTTPError(404, "Client introuvable.")
        self.db.run("INSERT INTO runs (run_id, org_id) VALUES (?,?) ON CONFLICT(run_id) DO UPDATE SET org_id=excluded.org_id",
                    (int(run_id), int(org_id) if org_id is not None else None))
        self.db.audit(user["id"], org_id, "run.assign", str(run_id))
        return {"ok": True}

    def runs_stats(self, req, user):
        rows = self.db.all("SELECT r.*, o.name AS org FROM runs r LEFT JOIN orgs o ON o.id=r.org_id "
                           "WHERE r.collected IS NOT NULL ORDER BY r.created")
        personas = {}
        for r in rows:
            for p in json.loads(r["results"] or "[]"):
                if p.get("score") is not None:
                    personas.setdefault(p["persona"], []).append({"run_id": r["run_id"], "created": r["created"],
                                                                  "score": p["score"]})
        return {"runs": [self.run_summary(r) for r in rows], "personas": personas}

    def runners(self, req, user):
        """What is running now: GitHub jobs (one runner each) and the local scheduler."""
        runs, error = self.refresh_runs()
        active = [r for r in runs if r.get("status") in ("queued", "in_progress", "waiting", "requested", "pending")]
        for r in active[:5]:
            try:
                r["jobs"] = github.jobs(r["id"], self.env)
            except github.GitHubError:
                r["jobs"] = []
        now, store = time.time(), self.store()
        upcoming = []
        for m in self.db.monitors(active_only=True):
            last = store.last_ts(dbm.check_id(m))
            due = (last or 0) + m["interval_minutes"] * 60
            upcoming.append({"id": m["id"], "name": m["name"], "type": m["type"], "org_id": m["org_id"],
                             "due": max(due, now), "last": last})
        orgs = {o["id"]: o["name"] for o in self.db.all("SELECT id, name FROM orgs")}
        for u in upcoming:
            u["org"] = orgs.get(u["org_id"])
        upcoming.sort(key=lambda u: u["due"])
        recent = [r for r in runs if r not in active][:10]
        return {"active": active, "recent": recent, "github_error": error,
                "scheduler": self.scheduler.snapshot() if self.scheduler else None,
                "queue": upcoming[:15], "browsers": {"limit": 2},
                "schedules": [dict(s, inputs=json.loads(s["inputs"])) for s in self.db.all(
                    "SELECT s.*, o.name AS org FROM schedules s LEFT JOIN orgs o ON o.id=s.org_id "
                    "WHERE s.active=1 ORDER BY s.next_run LIMIT 5")]}

    # Schedules
    def clean_schedule(self, body):
        cadence = body.get("cadence", "daily")
        if cadence not in CADENCES:
            raise HTTPError(400, "Fréquence inconnue.")
        org_id = body.get("org_id")
        if org_id not in (None, "") and not self.db.org(int(org_id)):
            raise HTTPError(404, "Client introuvable.")
        return {"name": text(body.get("name"), "Nom", 2, 80), "cadence": cadence,
                "hour": int(number(body.get("hour", 6), "Heure", 0, 23)),
                "minute": int(number(body.get("minute", 0), "Minute", 0, 59)),
                "weekday": int(number(body.get("weekday", 0), "Jour", 0, 6)),
                "org_id": int(org_id) if org_id not in (None, "") else None,
                "active": 1 if body.get("active", True) else 0,
                "inputs": json.dumps(test_inputs(body.get("inputs") or {}, self.personas()))}

    def schedule_view(self, s):
        return dict(s, inputs=json.loads(s["inputs"]), active=bool(s["active"]))

    def list_schedules(self, req, user):
        rows = self.db.all("SELECT s.*, o.name AS org FROM schedules s LEFT JOIN orgs o ON o.id=s.org_id "
                           "ORDER BY s.active DESC, s.next_run")
        return {"schedules": [self.schedule_view(s) for s in rows], "cadences": CADENCES, "timezone": TZ}

    def create_schedule(self, req, user):
        s = self.clean_schedule(req.json())
        s["next_run"] = next_run(s["cadence"], s["hour"], s["minute"], s["weekday"], time.time())
        sid = self.db.run(f"INSERT INTO schedules ({', '.join(s)}, created_by, created) VALUES "
                          f"({', '.join('?' * len(s))}, ?, ?)", (*s.values(), user["id"], time.time()))
        self.db.audit(user["id"], s["org_id"], "schedule.create", s["name"])
        return 201, {"id": sid}

    def update_schedule(self, req, user, sid):
        if not self.db.one("SELECT 1 FROM schedules WHERE id=?", (int(sid),)):
            raise HTTPError(404, "Programmation introuvable.")
        s = self.clean_schedule(req.json())
        s["next_run"] = next_run(s["cadence"], s["hour"], s["minute"], s["weekday"], time.time())
        self.db.run(f"UPDATE schedules SET {', '.join(k + '=?' for k in s)} WHERE id=?", (*s.values(), int(sid)))
        self.db.audit(user["id"], s["org_id"], "schedule.update", s["name"])
        return {"ok": True}

    def delete_schedule(self, req, user, sid):
        row = self.db.one("SELECT * FROM schedules WHERE id=?", (int(sid),))
        if not row:
            raise HTTPError(404, "Programmation introuvable.")
        self.db.run("DELETE FROM schedules WHERE id=?", (row["id"],))
        self.db.audit(user["id"], row["org_id"], "schedule.delete", row["name"])
        return 204, None

    def run_schedule(self, req, user, sid):
        row = self.db.one("SELECT * FROM schedules WHERE id=?", (int(sid),))
        if not row:
            raise HTTPError(404, "Programmation introuvable.")
        try:
            sent = launch(self.db, self.env, json.loads(row["inputs"]), row["org_id"], user["id"], row["id"])
        except github.GitHubError as e:
            raise HTTPError(502, str(e))
        self.db.run("UPDATE schedules SET last_run=?, last_error='' WHERE id=?", (time.time(), row["id"]))
        self.db.audit(user["id"], row["org_id"], "test.start", json.dumps(sent)[:400])
        return 201, {"ok": True, "inputs": sent}

    # AI tests launched by hand (the older endpoints, kept for the Tests page)
    def admin_tests(self, req, user):
        personas = [{"id": p["id"], "platform": p["platform"], "locale": p["locale"], "device": p["device"].get("name") or
                     p["device"].get("simulator"), "goal": p["goal"]} for p in self.personas()]
        local = self.db.all("SELECT t.*, o.name AS org FROM test_runs t LEFT JOIN orgs o ON o.id=t.org_id "
                            "ORDER BY t.ts DESC LIMIT 50")
        for t in local:
            t["inputs"] = json.loads(t["inputs"])
        runs, error = self.refresh_runs()
        return {"personas": personas, "launched": local, "runs": runs[:20], "github_error": error,
                "repo": github.settings(self.env)[1]}

    def admin_start_test(self, req, user):
        body = req.json()
        inputs = test_inputs(body, self.personas())
        org_id = body.get("org_id")
        org_id = int(org_id) if str(org_id or "").isdigit() else None
        try:
            sent = launch(self.db, self.env, inputs, org_id, user["id"])
        except github.GitHubError as e:
            raise HTTPError(502, str(e))
        self.db.audit(user["id"], org_id, "test.start", json.dumps(sent)[:400])
        return 201, {"ok": True, "inputs": sent}

    # Platform team
    def list_staff(self, req, user):
        return {"users": self.db.all("SELECT id, email, name, role, created, last_login, password_login, "
                                     "(SELECT COUNT(*) FROM passkeys p WHERE p.user_id=users.id) AS passkeys, "
                                     "(SELECT COUNT(*) FROM client_certs c WHERE c.user_id=users.id AND c.revoked IS NULL "
                                     "AND c.not_after > strftime('%s','now')) AS certs "
                                     "FROM users WHERE org_id IS NULL ORDER BY role DESC, email")}

    def add_staff(self, req, user):
        body = req.json()
        email = str(body.get("email", "")).strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise HTTPError(400, "Adresse e-mail invalide.")
        role = body.get("role", "operator")
        if role not in dbm.STAFF:
            raise HTTPError(400, "Rôle inconnu.")
        problem = auth.password_problem(str(body.get("password", "")))
        if problem:
            raise HTTPError(400, problem)
        if self.db.one("SELECT 1 FROM users WHERE email=?", (email,)):
            raise HTTPError(409, "Cette adresse a déjà un compte.")
        uid = self.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                          (email, text(body.get("name", ""), "Nom", 0, 80), role,
                           auth.hash_password(str(body["password"])), time.time()))
        self.db.audit(user["id"], None, "staff.add", f"{email} {role}")
        return 201, {"id": uid}

    def remove_staff(self, req, user, uid):
        if int(uid) == user["id"]:
            raise HTTPError(400, "Tu ne peux pas supprimer ton propre compte.")
        target = self.db.one("SELECT * FROM users WHERE id=? AND org_id IS NULL", (int(uid),))
        if not target:
            raise HTTPError(404, "Utilisateur introuvable.")
        self.db.run("DELETE FROM users WHERE id=?", (target["id"],))
        self.db.audit(user["id"], None, "staff.remove", target["email"])
        return 204, None
