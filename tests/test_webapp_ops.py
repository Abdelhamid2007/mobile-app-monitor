"""Running the platform from the web app: roles, runners and runs, AI test results, schedules,
scenario tests on phone screens and statistics."""
import calendar
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_monitor_journey import Handler as LoginPage, browser  # noqa: E402
from test_webapp import PASSWORD, Client  # noqa: E402
from webapp import auth, github, ops, results, stats  # noqa: E402
from webapp import db as dbm  # noqa: E402
from webapp.scheduler import Scheduler  # noqa: E402
from webapp.server import App  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = [{"id": 901, "status": "completed", "conclusion": "success", "created": "2026-12-01T10:00:30Z",
         "url": "https://github.com/x/y/actions/runs/901", "title": "Agent testers", "event": "workflow_dispatch"},
        {"id": 902, "status": "in_progress", "conclusion": None, "created": "2026-12-01T12:00:00Z",
         "url": "https://github.com/x/y/actions/runs/902", "title": "Agent testers", "event": "workflow_dispatch"}]
JOBS = [{"id": 1, "name": "test (anna)", "status": "in_progress", "conclusion": None, "runner": "GitHub Actions 12",
         "steps": [{"name": "Emulator + agent", "status": "in_progress", "conclusion": None, "number": 9}]}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "app.db")
        self.env = {"GITHUB_TOKEN": "t"}
        self.app = App(self.path, env=self.env, secure_cookies=False)
        for email, role in (("owner@p.ma", "owner"), ("ops@p.ma", "operator")):
            self.app.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                            (email, "", role, auth.hash_password(PASSWORD), time.time()))
        self.owner, self.ops = Client(self.app, "10.1.0.1"), Client(self.app, "10.1.0.2")
        self.owner.login("owner@p.ma")
        self.ops.login("ops@p.ma")
        self.org_a = self.owner.call("POST", "/api/admin/orgs", {"name": "Banque A", "plan": "pro", "admin_email": "a@a.ma",
                                                                "admin_password": PASSWORD})[1]
        self.org_b = self.owner.call("POST", "/api/admin/orgs", {"name": "Banque B", "admin_email": "b@b.ma",
                                                                "admin_password": PASSWORD})[1]
        self.a, self.b = Client(self.app, "10.1.0.3"), Client(self.app, "10.1.0.4")
        self.a.login("a@a.ma")
        self.b.login("b@b.ma")

    def tearDown(self):
        self.tmp.cleanup()


class Roles(Base):
    def test_operator_runs_the_platform_but_does_not_manage_clients(self):
        self.assertEqual(self.ops.call("GET", "/api/me")[1]["role"], "operator")
        self.assertEqual(self.ops.call("GET", "/api/admin/overview")[0], 200)
        self.assertEqual(self.ops.call("GET", "/api/admin/audit")[0], 200)
        self.assertEqual(self.ops.call("GET", "/api/ops/schedules")[0], 200)
        self.assertEqual(self.ops.call("POST", "/api/admin/orgs", {"name": "X", "admin_email": "x@x.ma",
                                                                   "admin_password": PASSWORD})[0], 403)
        self.assertEqual(self.ops.call("PUT", f"/api/admin/orgs/{self.org_a['id']}", {"plan": "free"})[0], 403)
        self.assertEqual(self.ops.call("GET", "/api/admin/staff")[0], 403)
        uid = self.a.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.ops.call("POST", f"/api/admin/users/{uid}/password", {"password": "nouveau-pass-1"})[0], 403)
        # inside a client's space, the operator acts as its administrator
        status, m, _ = self.ops.call("POST", f"/api/monitors?org={self.org_a['id']}", {"name": "Site", "url": "https://a.ma"})
        self.assertEqual(status, 201, m)

    def test_clients_cannot_reach_the_platform_tools(self):
        for path in ("/api/ops/runners", "/api/ops/schedules", "/api/runs/stats", "/api/admin/staff"):
            self.assertEqual(self.a.call("GET", path)[0], 403, path)
        self.assertEqual(self.a.call("POST", "/api/runs/901/collect")[0], 403)
        self.assertEqual(self.a.call("POST", "/api/runs/901/cancel")[0], 403)

    def test_owner_manages_the_platform_team(self):
        status, data, _ = self.owner.call("POST", "/api/admin/staff", {"email": "new@p.ma", "password": PASSWORD})
        self.assertEqual(status, 201, data)
        self.assertEqual(self.owner.call("POST", "/api/admin/staff", {"email": "new@p.ma", "password": PASSWORD})[0], 409)
        self.assertEqual(self.owner.call("POST", "/api/admin/staff", {"email": "x@p.ma", "role": "admin",
                                                                     "password": PASSWORD})[0], 400)
        staff = self.owner.call("GET", "/api/admin/staff")[1]["users"]
        self.assertEqual(sorted(u["role"] for u in staff), ["operator", "operator", "owner"])
        me = self.owner.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.owner.call("DELETE", f"/api/admin/staff/{me}")[0], 400)
        a_admin = self.a.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.owner.call("DELETE", f"/api/admin/staff/{a_admin}")[0], 404)   # not platform staff
        self.assertEqual(self.owner.call("DELETE", f"/api/admin/staff/{data['id']}")[0], 204)

    def test_client_team_cannot_create_platform_roles(self):
        self.assertEqual(self.a.call("POST", "/api/team", {"email": "z@a.ma", "role": "operator", "password": PASSWORD})[0], 400)

    def test_old_database_gets_the_new_column(self):
        path = os.path.join(self.tmp.name, "old.db")
        import sqlite3
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE test_runs (id INTEGER PRIMARY KEY, org_id INTEGER, user_id INTEGER, ts REAL NOT NULL, "
                  "inputs TEXT NOT NULL, run_id INTEGER, run_url TEXT)")
        c.commit()
        c.close()
        db = dbm.DB(path)
        self.assertIn("schedule_id", [r["name"] for r in db.all("PRAGMA table_info(test_runs)")])


class Runs(Base):
    def launch(self, org_id=None):
        with mock.patch.object(github, "dispatch", side_effect=lambda inputs, env: inputs), \
                mock.patch.object(github, "runs", return_value=[]):
            body = {"android": ["anna"]}
            if org_id:
                body["org_id"] = org_id
            return self.ops.call("POST", "/api/admin/tests", body)

    def test_launches_are_linked_to_their_run_and_client(self):
        self.assertEqual(self.launch(self.org_a["id"])[0], 201)
        self.app.db.run("UPDATE test_runs SET ts=?", (calendar.timegm((2026, 12, 1, 10, 0, 0)),))
        with mock.patch.object(github, "runs", return_value=RUNS):
            data = self.ops.call("GET", "/api/runs")[1]
        by_id = {r["run_id"]: r for r in data["runs"]}
        self.assertEqual(by_id[901]["org"], "Banque A")
        self.assertIsNone(by_id[902]["org"])
        self.assertEqual(data["launches"][0]["run_id"], 901)
        # the client sees its own run only, without calling GitHub
        with mock.patch.object(github, "runs", side_effect=AssertionError("no GitHub call for a client")):
            self.assertEqual([r["run_id"] for r in self.a.call("GET", "/api/runs")[1]["runs"]], [901])
            self.assertEqual(self.b.call("GET", "/api/runs")[1]["runs"], [])
            self.assertEqual(self.b.call("GET", "/api/runs/901")[0], 404)
            self.assertEqual(self.a.call("GET", "/api/runs/901")[0], 200)

    def test_assign_a_run_to_a_client(self):
        with mock.patch.object(github, "runs", return_value=RUNS):
            self.ops.call("GET", "/api/runs")
        self.assertEqual(self.ops.call("PUT", "/api/runs/902/org", {"org_id": self.org_b["id"]})[0], 200)
        self.assertEqual([r["run_id"] for r in self.b.call("GET", "/api/runs")[1]["runs"]], [902])
        self.assertEqual(self.ops.call("PUT", "/api/runs/902/org", {"org_id": 999})[0], 404)

    def test_run_detail_cancel_and_rerun(self):
        with mock.patch.object(github, "run", return_value=RUNS[1]), mock.patch.object(github, "jobs", return_value=JOBS):
            status, data, _ = self.ops.call("GET", "/api/runs/902")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["jobs"][0]["runner"], "GitHub Actions 12")
        self.assertEqual(data["run"]["status"], "in_progress")
        with mock.patch.object(github, "cancel") as cancel, mock.patch.object(github, "rerun_failed") as rerun:
            self.assertEqual(self.ops.call("POST", "/api/runs/902/cancel")[0], 200)
            self.assertEqual(self.ops.call("POST", "/api/runs/902/rerun")[0], 200)
        cancel.assert_called_once()
        rerun.assert_called_once()
        with mock.patch.object(github, "cancel", side_effect=github.GitHubError("non")):
            self.assertEqual(self.ops.call("POST", "/api/runs/902/cancel")[0], 502)

    def test_runners_show_active_jobs_and_the_local_queue(self):
        self.ops.call("POST", f"/api/monitors?org={self.org_a['id']}", {"name": "Site", "url": "https://a.ma"})
        with mock.patch.object(github, "runs", return_value=RUNS), mock.patch.object(github, "jobs", return_value=JOBS):
            status, data, _ = self.ops.call("GET", "/api/ops/runners")
        self.assertEqual(status, 200, data)
        self.assertEqual([r["id"] for r in data["active"]], [902])
        self.assertEqual(data["active"][0]["jobs"][0]["steps"][0]["name"], "Emulator + agent")
        self.assertEqual([r["id"] for r in data["recent"]], [901])
        self.assertEqual(data["queue"][0]["name"], "Site")
        self.assertEqual(data["queue"][0]["org"], "Banque A")

    def test_github_unreachable_is_reported_not_fatal(self):
        with mock.patch.object(github, "runs", side_effect=github.GitHubError("GitHub injoignable")):
            data = self.ops.call("GET", "/api/ops/runners")[1]
        self.assertEqual(data["github_error"], "GitHub injoignable")


def make_key(folder):
    priv, pub = os.path.join(folder, "priv.pem"), os.path.join(folder, "results_public.pem")
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", priv],
                   check=True, capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", priv, "-pubout", "-out", pub], check=True, capture_output=True)
    return priv, pub


def encrypted_artifact(folder, pub, persona, files):
    """What the workflow uploads for one persona: scripts/encrypt_results.sh run on results/."""
    work = os.path.join(folder, "work-" + persona)
    os.makedirs(os.path.join(work, "results", persona))
    shutil.copy(pub, os.path.join(work, "results_public.pem"))
    for name, data in files.items():
        with open(os.path.join(work, "results", persona, name), "wb") as f:
            f.write(data)
    subprocess.run(["bash", os.path.join(ROOT, "scripts", "encrypt_results.sh"), persona], cwd=work, check=True,
                   capture_output=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in os.listdir(os.path.join(work, "results.enc")):
            z.write(os.path.join(work, "results.enc", name), name)
    return buf.getvalue()


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@unittest.skipUnless(shutil.which("openssl") and shutil.which("bash"), "openssl is needed")
class Results(Base):
    def test_collect_decrypts_indexes_and_serves_the_screens(self):
        priv, pub = make_key(self.tmp.name)
        self.env["RESULTS_PRIVATE_KEY"] = priv
        findings = {"score": 6, "issues": [{"title": "Bouton caché", "severity": "major", "screen": "Accueil",
                                            "screens": ["02"]}, {"title": "x", "severity": "weird"}]}
        zips = {11: encrypted_artifact(self.tmp.name, pub, "anna", {"01.png": PNG, "02.png": PNG, "10.png": PNG,
                                                                    "report.md": "# Rapport".encode(),
                                                                    "findings.json": json.dumps(findings).encode()})}
        arts = [{"id": 11, "name": "results-anna", "bytes": 1, "expired": False},
                {"id": 12, "name": "app-android", "bytes": 1, "expired": False}]
        with mock.patch.object(github, "artifacts", return_value=arts), \
                mock.patch.object(github, "download_artifact", side_effect=lambda aid, env, **kw: zips[aid]):
            status, data, _ = self.ops.call("POST", "/api/runs/901/collect")
        self.assertEqual(status, 200, data)
        anna = data["results"][0]
        self.assertEqual((anna["persona"], anna["platform"], anna["score"]), ("anna", "android", 6.0))
        self.assertEqual(anna["screens"], ["01.png", "02.png", "10.png"])
        self.assertEqual([i["severity"] for i in anna["issues"]], ["major", "minor"])
        self.assertTrue(anna["report"])
        q = f"artifact={anna['artifact']}&persona=anna"
        status, body, headers = self.ops.call("GET", f"/api/runs/901/file?{q}&name=02.png")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/png", PNG))
        self.assertEqual(self.ops.call("GET", f"/api/runs/901/file?{q}&name=report.md")[1], "# Rapport".encode())
        self.assertEqual(self.ops.call("GET", f"/api/runs/901/file?{q}&name=findings.json")[0], 404)
        self.assertEqual(self.ops.call("GET", "/api/runs/901/file?artifact=..&persona=anna&name=02.png")[0], 404)
        # a client reads it only once the run is theirs
        self.assertEqual(self.a.call("GET", f"/api/runs/901/file?{q}&name=02.png")[0], 404)
        self.ops.call("PUT", "/api/runs/901/org", {"org_id": self.org_a["id"]})
        self.assertEqual(self.a.call("GET", f"/api/runs/901/file?{q}&name=02.png")[0], 200)
        self.assertEqual(self.a.call("GET", "/api/runs/901")[1]["results"][0]["score"], 6.0)
        self.assertEqual(self.b.call("GET", f"/api/runs/901/file?{q}&name=02.png")[0], 404)
        st = self.ops.call("GET", "/api/runs/stats")[1]
        self.assertEqual(st["personas"]["anna"][0]["score"], 6.0)
        self.assertEqual(st["runs"][0]["issues"]["major"], 1)

    def test_wrong_key_and_missing_key(self):
        self.assertEqual(self.ops.call("POST", "/api/runs/901/collect")[0], 400)   # no RESULTS_PRIVATE_KEY
        priv, pub = make_key(self.tmp.name)
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(other)
        wrong, _ = make_key(other)
        self.env["RESULTS_PRIVATE_KEY"] = wrong
        z = encrypted_artifact(self.tmp.name, pub, "anna", {"01.png": PNG})
        with mock.patch.object(github, "artifacts", return_value=[{"id": 1, "name": "results-anna", "expired": False}]), \
                mock.patch.object(github, "download_artifact", return_value=z):
            status, data, _ = self.ops.call("POST", "/api/runs/901/collect")
        self.assertEqual(status, 400)
        self.assertIn("clé privée", data["error"])

    def test_archive_escaping_the_folder_is_refused(self):
        for evil in ("../evil.txt", "/abs.txt"):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:
                info = tarfile.TarInfo(evil)
                info.size = 1
                t.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(results.ResultsError):
                results.safe_extract(buf.getvalue(), os.path.join(self.tmp.name, "out"))
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            info = tarfile.TarInfo("results/link")
            info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            t.addfile(info)
        with self.assertRaises(results.ResultsError):
            results.safe_extract(buf.getvalue(), os.path.join(self.tmp.name, "out2"))


class Download(unittest.TestCase):
    def test_redirect_is_followed_without_the_token(self):
        seen = []

        class Opener:
            def open(self, req, timeout):
                seen.append(dict(req.header_items()))
                raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://blob.example/a.zip"}, None)

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def plain(req, timeout):
            seen.append(dict(req.header_items()))
            return Resp(b"zipdata")
        data = github.download_artifact(5, {"GITHUB_TOKEN": "secret", "GITHUB_REPO": "me/app"}, opener=Opener(),
                                        plain_urlopen=plain)
        self.assertEqual(data, b"zipdata")
        self.assertEqual(seen[0]["Authorization"], "Bearer secret")
        self.assertNotIn("Authorization", seen[1])


class Schedules(Base):
    BODY = {"name": "Nuit Android", "cadence": "daily", "hour": 3, "minute": 30, "inputs": {"android": ["anna"]}}

    def test_next_run_in_moroccan_time(self):
        def local(ts):
            return datetime.datetime.fromtimestamp(ts, ops.local_tz()).strftime("%Y-%m-%d %H:%M %a")
        now = calendar.timegm((2026, 12, 2, 12, 0, 0))   # Wednesday, around midday in Casablanca
        self.assertEqual(local(ops.next_run("daily", 3, 30, 0, now)), "2026-12-03 03:30 Thu")
        self.assertEqual(local(ops.next_run("daily", 23, 0, 0, now)), "2026-12-02 23:00 Wed")
        self.assertEqual(local(ops.next_run("weekly", 9, 0, 0, now)), "2026-12-07 09:00 Mon")
        saturday = calendar.timegm((2026, 12, 5, 17, 0, 0))
        self.assertEqual(local(ops.next_run("weekdays", 7, 0, 0, saturday)), "2026-12-07 07:00 Mon")

    def test_create_validate_update_delete(self):
        self.assertEqual(self.ops.call("POST", "/api/ops/schedules", dict(self.BODY, cadence="hourly"))[0], 400)
        self.assertEqual(self.ops.call("POST", "/api/ops/schedules", dict(self.BODY, inputs={}))[0], 400)
        self.assertEqual(self.ops.call("POST", "/api/ops/schedules", dict(self.BODY, hour=25))[0], 400)
        status, data, _ = self.ops.call("POST", "/api/ops/schedules", dict(self.BODY, org_id=self.org_a["id"]))
        self.assertEqual(status, 201, data)
        listed = self.ops.call("GET", "/api/ops/schedules")[1]["schedules"][0]
        self.assertEqual((listed["org"], listed["inputs"]["android_personas"]), ("Banque A", "anna"))
        self.assertGreater(listed["next_run"], time.time())
        self.assertEqual(self.ops.call("PUT", f"/api/ops/schedules/{data['id']}", dict(self.BODY, active=False))[0], 200)
        self.assertFalse(self.ops.call("GET", "/api/ops/schedules")[1]["schedules"][0]["active"])
        self.assertEqual(self.ops.call("DELETE", f"/api/ops/schedules/{data['id']}")[0], 204)
        self.assertEqual(self.ops.call("DELETE", f"/api/ops/schedules/{data['id']}")[0], 404)

    def test_due_schedules_are_launched_by_the_scheduler(self):
        sid = self.ops.call("POST", "/api/ops/schedules", dict(self.BODY, org_id=self.org_a["id"]))[1]["id"]
        self.app.db.run("UPDATE schedules SET next_run=? WHERE id=?", (time.time() - 5, sid))
        sched = Scheduler(dbm.DB(self.path), env=self.env)
        with mock.patch.object(github, "dispatch", side_effect=lambda inputs, env: inputs) as sent:
            sched.round()
            sched.round()   # not due any more
        self.assertEqual(sent.call_count, 1)
        self.assertEqual(sched.snapshot()["campaigns_launched"], 1)
        row = self.app.db.one("SELECT * FROM schedules WHERE id=?", (sid,))
        self.assertGreater(row["next_run"], time.time())
        launch = self.app.db.one("SELECT * FROM test_runs")
        self.assertEqual((launch["schedule_id"], launch["org_id"]), (sid, self.org_a["id"]))

    def test_failed_launch_is_kept_and_retried_next_time(self):
        sid = self.ops.call("POST", "/api/ops/schedules", self.BODY)[1]["id"]
        self.app.db.run("UPDATE schedules SET next_run=? WHERE id=?", (time.time() - 5, sid))
        with mock.patch.object(github, "dispatch", side_effect=github.GitHubError("jeton expiré")):
            ops.run_due_schedules(self.app.db, self.env)
        self.assertEqual(self.app.db.one("SELECT last_error FROM schedules")["last_error"], "jeton expiré")

    def test_run_now(self):
        sid = self.ops.call("POST", "/api/ops/schedules", self.BODY)[1]["id"]
        with mock.patch.object(github, "dispatch", side_effect=lambda inputs, env: inputs):
            self.assertEqual(self.ops.call("POST", f"/api/ops/schedules/{sid}/run")[0], 201)
        self.assertEqual(self.app.db.one("SELECT schedule_id FROM test_runs")["schedule_id"], sid)


class Stats(Base):
    def test_daily_per_service_and_per_step(self):
        a = self.org_a["id"]
        site = self.ops.call("POST", f"/api/monitors?org={a}", {"name": "Site", "url": "https://a.ma"})[1]
        store = self.app.store()
        now = time.time()
        today = now - (now % 86400)
        for i, (ok, ms) in enumerate([(True, 100), (True, 300), (False, None), (True, 200)]):
            store.add_check(f"m{site['id']}", {"ok": ok, "ms": ms, "status": 200, "error": "",
                                                "steps": [{"name": "Ouvrir", "ms": 50 + i, "ok": True},
                                                          {"name": "Payer", "ms": 80, "ok": ok}]}, today + 60 + i)
        store.start_incident(f"m{site['id']}", today + 62, "HTTP 503")
        inc = store.open_incident(f"m{site['id']}")
        store.end_incident(inc["id"], today + 62 + 600)
        status, data, _ = self.a.call("GET", "/api/stats?days=7")
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["daily"]), 7)
        t = data["totals"]
        self.assertEqual((t["checks"], t["failed"], t["uptime"], t["avg_ms"]), (4, 1, 75.0, 200))
        self.assertEqual((t["incidents"], t["downtime_s"], t["mttr_s"]), (1, 600, 600))
        self.assertEqual(data["daily"][-1]["checks"], 4)
        self.assertEqual(data["monitors"][0]["downtime_s"], 600)
        pay = next(s for s in data["steps"] if s["step"] == "Payer")
        self.assertEqual((pay["runs"], pay["failed"]), (4, 1))
        self.assertEqual(self.b.call("GET", "/api/stats")[1]["totals"]["checks"], 0)

    def test_p95(self):
        self.assertEqual(stats.p95([1, 2, 3, None]), 3)
        self.assertIsNone(stats.p95([]))


class Scenarios(Base):
    JOURNEY = {"url": "https://a.ma", "device": "iPhone 15", "steps": [{"action": "script", "code": "return 1"}]}

    def test_validation(self):
        self.owner.call("PUT", f"/api/admin/orgs/{self.org_b['id']}", {"plan": "free"})
        self.assertEqual(self.a.call("GET", "/api/devices")[1]["devices"][0]["name"], "iPhone 15")
        self.assertEqual(self.a.call("POST", "/api/monitors/test", {"name": "x", "url": "https://a.ma"})[0], 400)
        self.assertEqual(self.b.call("POST", "/api/monitors/test", {"name": "x", "type": "journey",
                                                                    "journey": self.JOURNEY, "interval_minutes": 15})[0], 409)
        status, data, _ = self.a.call("POST", "/api/monitors/test", {"name": "x", "type": "journey",
                                                                     "journey": dict(self.JOURNEY, device="Nokia 3310")})
        self.assertEqual(status, 400, data)
        self.assertEqual(self.a.call("POST", "/api/team", {"email": "r@a.ma", "password": PASSWORD})[0], 201)
        reader = Client(self.app, "10.1.0.9")
        reader.login("r@a.ma")
        self.assertEqual(reader.call("POST", "/api/monitors/test", {"name": "x", "type": "journey",
                                                                    "journey": self.JOURNEY})[0], 403)

    @unittest.skipUnless(browser(), "Playwright or a Chromium is not installed")
    def test_scenario_plays_on_a_phone_and_returns_each_screen(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LoginPage)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        j = {"url": url, "device": "Pixel 7", "steps": [
            {"name": "Deux champs", "action": "script", "code": "assert($$('input').length === 2); return document.title || 'ok'"},
            {"action": "fill", "label": "E-mail", "value": "a@b.ma"},
            {"action": "click", "role": "button", "text": "Se connecter"},
            {"name": "Solde", "action": "script", "code": "await waitFor(() => text('h1').includes('Solde'), 5000)"}]}
        env = dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
        if browser():
            env["JOURNEY_BROWSER"] = browser()
        try:
            with mock.patch.dict(os.environ, env):
                status, data, _ = self.a.call("POST", "/api/monitors/test", {"name": "Connexion", "type": "journey", "journey": j})
                self.assertEqual(status, 200, data)
                self.assertTrue(data["ok"], data)
                self.assertEqual(len(data["steps"]), 5)
                self.assertTrue(all(s["shot"] for s in data["steps"]))
                self.assertEqual(data["viewport"]["width"], 412)
                # the same scenario saved, then checked now with its screens
                m = self.a.call("POST", "/api/monitors", {"name": "Connexion", "type": "journey", "journey": j,
                                                          "interval_minutes": 15})[1]
                with mock.patch("sys.stdout", io.StringIO()):
                    status, run, _ = self.a.call("POST", f"/api/monitors/{m['id']}/run?shots=1")
                self.assertEqual(status, 200, run)
                self.assertTrue(run["result"]["ok"], run)
                self.assertEqual(len(run["result"]["shots"]), 5)
                stored = self.a.call("GET", f"/api/monitors/{m['id']}")[1]["recent"][0]["steps"]
                self.assertNotIn("shot", stored[0])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
