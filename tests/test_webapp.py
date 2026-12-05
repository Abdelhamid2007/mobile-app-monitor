"""The web application: sessions, isolation between clients, plan limits, owner dashboard."""
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from webapp import auth, github  # noqa: E402
from webapp import db as dbm  # noqa: E402
from webapp.scheduler import Scheduler  # noqa: E402
from webapp.server import App  # noqa: E402
from webapp.__main__ import main as cli_main  # noqa: E402

PASSWORD = "correct-horse-1"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        code = 500 if self.path == "/error" else 200
        body = b"<html><body>Bienvenue</body></html>"
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Client:
    """A browser: keeps the session cookie and sends the CSRF header."""

    def __init__(self, app, ip="10.0.0.1"):
        self.app, self.ip, self.cookie, self.csrf = app, ip, "", ""
        self.headers = {}   # extra WSGI environ entries, e.g. {"HTTP_X_CLIENT_CERT": ...}

    def call(self, method, path, body=None, csrf=True):
        path, _, query = path.partition("?")
        raw = json.dumps(body).encode() if body is not None else b""
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "REMOTE_ADDR": self.ip,
                   "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw), "HTTP_COOKIE": self.cookie}
        if csrf and self.csrf:
            environ["HTTP_X_CSRF_TOKEN"] = self.csrf
        environ.update(self.headers)
        out = {}

        def start(status, headers):
            out["status"], out["headers"] = int(status.split()[0]), headers
        data = b"".join(self.app(environ, start))
        for k, v in out["headers"]:
            if k == "Set-Cookie":
                self.cookie = v.split(";")[0]
        ctype = dict(out["headers"]).get("Content-Type", "")
        payload = json.loads(data) if data and ctype.startswith("application/json") else data
        return out["status"], payload, dict(out["headers"])

    def login(self, email, password=PASSWORD):
        status, data, _ = self.call("POST", "/api/login", {"email": email, "password": password})
        if status == 200:
            self.csrf = data["csrf"]
        return status, data


class WebAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.site.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.site.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "app.db")
        self.app = App(self.path, env={}, secure_cookies=False)
        db = self.app.db
        db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
               ("owner@test.ma", "Owner", "owner", auth.hash_password(PASSWORD), time.time()))
        self.owner = Client(self.app)
        self.assertEqual(self.owner.login("owner@test.ma")[0], 200)
        self.org_a = self.make_org("Banque A", "admin@a.ma")
        self.org_b = self.make_org("Banque B", "admin@b.ma")
        self.a, self.b = Client(self.app, "10.0.0.2"), Client(self.app, "10.0.0.3")
        self.a.login("admin@a.ma")
        self.b.login("admin@b.ma")

    def tearDown(self):
        self.tmp.cleanup()

    def make_org(self, name, email, plan="starter"):
        status, data, _ = self.owner.call("POST", "/api/admin/orgs", {"name": name, "plan": plan, "admin_email": email,
                                                                     "admin_password": PASSWORD})
        self.assertEqual(status, 201, data)
        return data

    def add_monitor(self, client, **extra):
        body = {"name": "Accueil", "url": self.base + "/", "interval_minutes": 5} | extra
        return client.call("POST", "/api/monitors", body)

    # Sessions
    def test_login_sets_a_strict_http_only_cookie(self):
        c = Client(self.app, "10.0.0.9")
        status, data, headers = c.call("POST", "/api/login", {"email": "ADMIN@a.ma", "password": PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        self.assertEqual(c.call("GET", "/api/me")[1]["org"]["name"], "Banque A")

    def test_wrong_password_and_throttle(self):
        c = Client(self.app, "10.0.0.9")
        self.assertEqual(c.login("admin@a.ma", "nope-nope-nope")[0], 401)
        self.assertEqual(c.login("nobody@a.ma")[0], 401)
        for _ in range(8):
            c.login("admin@a.ma", "wrong-password")
        self.assertEqual(c.login("admin@a.ma")[0], 429)

    def test_requests_need_a_session_and_a_csrf_token(self):
        self.assertEqual(Client(self.app).call("GET", "/api/monitors")[0], 401)
        self.assertEqual(self.a.call("POST", "/api/monitors", {"name": "x", "url": self.base}, csrf=False)[0], 403)

    def test_logout_ends_the_session(self):
        self.a.call("POST", "/api/logout")
        self.assertEqual(self.a.call("GET", "/api/me")[0], 401)

    def test_password_change(self):
        self.assertEqual(self.a.call("POST", "/api/me/password", {"current": "bad", "new": "another-pass-2"})[0], 400)
        self.assertEqual(self.a.call("POST", "/api/me/password", {"current": PASSWORD, "new": "short"})[0], 400)
        self.assertEqual(self.a.call("POST", "/api/me/password", {"current": PASSWORD, "new": "another-pass-2"})[0], 200)
        self.assertEqual(Client(self.app, "10.0.0.8").login("admin@a.ma", "another-pass-2")[0], 200)

    def test_suspended_client_cannot_log_in(self):
        self.owner.call("PUT", f"/api/admin/orgs/{self.org_a['id']}", {"active": False})
        self.assertEqual(self.a.call("GET", "/api/me")[0], 401)   # sessions closed
        self.assertEqual(Client(self.app, "10.0.0.7").login("admin@a.ma")[0], 403)

    # Monitors
    def test_create_list_update_delete_monitor(self):
        status, m, _ = self.add_monitor(self.a)
        self.assertEqual(status, 201, m)
        self.assertEqual(m["state"], "unknown")
        _, data, _ = self.a.call("GET", "/api/monitors")
        self.assertEqual([x["name"] for x in data["monitors"]], ["Accueil"])
        status, m2, _ = self.a.call("PUT", f"/api/monitors/{m['id']}", {"name": "Accueil 2", "url": self.base + "/x"})
        self.assertEqual((status, m2["name"]), (200, "Accueil 2"))
        self.assertEqual(self.a.call("DELETE", f"/api/monitors/{m['id']}")[0], 204)
        self.assertEqual(self.a.call("GET", f"/api/monitors/{m['id']}")[0], 404)

    def test_monitor_validation(self):
        self.assertEqual(self.add_monitor(self.a, url="ftp://x.ma")[0], 400)
        self.assertEqual(self.add_monitor(self.a, interval_minutes=1)[0], 400)   # starter: 5 minutes minimum
        self.assertEqual(self.add_monitor(self.a, expect_low=500, expect_high=200)[0], 400)
        self.assertEqual(self.add_monitor(self.a, type="journey", journey="{bad")[0], 400)

    def test_plan_limits(self):
        self.owner.call("PUT", f"/api/admin/orgs/{self.org_a['id']}", {"plan": "free"})
        self.assertEqual(self.add_monitor(self.a, interval_minutes=15)[0], 201)
        status, data, _ = self.add_monitor(self.a, interval_minutes=15)
        self.assertEqual(status, 409)
        self.assertIn(dbm.PLANS["free"]["label"], data["error"])

    def test_clients_cannot_see_each_other(self):
        _, m, _ = self.add_monitor(self.a)
        self.assertEqual(self.b.call("GET", f"/api/monitors/{m['id']}")[0], 404)
        self.assertEqual(self.b.call("DELETE", f"/api/monitors/{m['id']}")[0], 404)
        self.assertEqual(self.b.call("POST", f"/api/monitors/{m['id']}/run")[0], 404)
        self.assertEqual(self.b.call("GET", "/api/monitors")[1]["monitors"], [])
        self.assertEqual(self.b.call("GET", "/api/monitors?org=" + str(self.org_a["id"]))[1]["monitors"], [])
        self.assertEqual(self.a.call("GET", "/api/admin/overview")[0], 403)

    def test_members_read_but_do_not_change(self):
        self.assertEqual(self.a.call("POST", "/api/team", {"email": "lecteur@a.ma", "role": "member", "password": PASSWORD})[0], 201)
        reader = Client(self.app, "10.0.0.5")
        reader.login("lecteur@a.ma")
        _, m, _ = self.add_monitor(self.a)
        self.assertEqual(reader.call("GET", f"/api/monitors/{m['id']}")[0], 200)
        self.assertEqual(reader.call("DELETE", f"/api/monitors/{m['id']}")[0], 403)
        self.assertEqual(reader.call("PUT", "/api/settings", {})[0], 403)

    def test_run_now_stores_the_check_and_feeds_the_series(self):
        _, ok, _ = self.add_monitor(self.a)
        _, bad, _ = self.add_monitor(self.a, name="Erreur", url=self.base + "/error")
        with mock.patch("sys.stdout", io.StringIO()):
            status, data, _ = self.a.call("POST", f"/api/monitors/{ok['id']}/run")
            self.assertEqual(status, 200, data)
            self.assertTrue(data["result"]["ok"])
            self.assertEqual(data["monitor"]["state"], "up")
            _, data, _ = self.a.call("POST", f"/api/monitors/{bad['id']}/run")
        self.assertFalse(data["result"]["ok"])
        _, series, _ = self.a.call("GET", f"/api/monitors/{ok['id']}/series?hours=24")
        self.assertEqual(len(series["points"]), 1)
        self.assertEqual(len(series["days"]), 90)
        self.assertEqual(series["stats"]["checks"], 1)
        _, detail, _ = self.a.call("GET", f"/api/monitors/{ok['id']}")
        self.assertEqual(len(detail["recent"]), 1)
        self.assertEqual(self.a.call("GET", f"/api/monitors/{ok['id']}/capture")[0], 404)

    def test_deleting_a_monitor_forgets_its_history(self):
        _, m, _ = self.add_monitor(self.a)
        with mock.patch("sys.stdout", io.StringIO()):
            self.a.call("POST", f"/api/monitors/{m['id']}/run")
        self.a.call("DELETE", f"/api/monitors/{m['id']}")
        n = self.app.store().db.execute("SELECT COUNT(*) FROM checks WHERE monitor=?", (f"m{m['id']}",)).fetchone()[0]
        self.assertEqual(n, 0)

    # Settings, team, reports, status page
    def test_settings_validation(self):
        self.assertEqual(self.a.call("PUT", "/api/settings", {"email_to": ["pas-un-email"]})[0], 400)
        self.assertEqual(self.a.call("PUT", "/api/settings", {"whatsapp_to": ["0612"]})[0], 400)
        status, data, _ = self.a.call("PUT", "/api/settings", {"email_to": ["ops@a.ma"], "whatsapp_to": ["+212 6 12 34 56 78"],
                                                                "failures_before_alert": 3, "status_page_public": True})
        self.assertEqual(status, 200, data)
        self.assertEqual((data["email_to"], data["whatsapp_to"]), (["ops@a.ma"], ["+212612345678"]))
        self.assertTrue(data["status_page_public"])

    def test_team(self):
        self.assertEqual(self.a.call("POST", "/api/team", {"email": "admin@b.ma", "password": PASSWORD})[0], 409)
        self.assertEqual(self.a.call("POST", "/api/team", {"email": "x@a.ma", "password": "court"})[0], 400)
        _, me, _ = self.a.call("GET", "/api/me")
        self.assertEqual(self.a.call("DELETE", f"/api/team/{me['id']}")[0], 400)
        b_admin = self.b.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.a.call("DELETE", f"/api/team/{b_admin}")[0], 404)

    def test_monthly_report(self):
        self.add_monitor(self.a)
        status, data, _ = self.a.call("GET", "/api/report?month=2026-11")
        self.assertEqual(status, 200)
        self.assertIn("Banque A", data["html"])
        self.assertEqual(self.a.call("GET", "/api/report?month=novembre")[0], 400)

    def test_status_page_is_private_until_published(self):
        self.add_monitor(self.a)
        slug = self.org_a["slug"]
        self.assertEqual(Client(self.app).call("GET", f"/status/{slug}")[0], 404)
        self.a.call("PUT", "/api/settings", {"status_page_public": True})
        status, body, _ = Client(self.app).call("GET", f"/status/{slug}")
        self.assertEqual(status, 200)
        self.assertIn(b"Accueil", body)

    # Owner
    def test_owner_works_inside_a_chosen_client(self):
        self.assertEqual(self.owner.call("GET", "/api/monitors")[0], 400)
        status, m, _ = self.owner.call("POST", f"/api/monitors?org={self.org_b['id']}",
                                       {"name": "Par le propriétaire", "url": self.base})
        self.assertEqual(status, 201)
        self.assertEqual([x["name"] for x in self.b.call("GET", "/api/monitors")[1]["monitors"]], ["Par le propriétaire"])

    def test_overview(self):
        _, m, _ = self.add_monitor(self.a, url=self.base + "/error")
        with mock.patch("sys.stdout", io.StringIO()):
            for _ in range(2):
                self.a.call("POST", f"/api/monitors/{m['id']}/run")
        status, data, _ = self.owner.call("GET", "/api/admin/overview")
        self.assertEqual(status, 200)
        self.assertEqual(data["totals"]["clients"], 2)
        self.assertEqual(data["totals"]["checks_24h"], 2)
        self.assertEqual(data["totals"]["failed_24h"], 2)
        self.assertEqual(data["totals"]["mrr_mad"], 2 * dbm.PLANS["starter"]["price_mad"])
        self.assertEqual(len(data["open_incidents"]), 1)
        self.assertEqual({c["name"]: c["down"] for c in data["clients"]}, {"Banque A": 1, "Banque B": 0})

    def test_admin_org_management(self):
        self.assertNotEqual(self.make_org("Banque A", "autre@a.ma")["slug"], self.org_a["slug"])
        _, orgs, _ = self.owner.call("GET", "/api/admin/orgs")
        self.assertEqual(len(orgs["orgs"]), 3)
        oid = self.org_b["id"]
        self.assertEqual(self.owner.call("DELETE", f"/api/admin/orgs/{oid}")[0], 400)
        self.assertEqual(self.owner.call("DELETE", f"/api/admin/orgs/{oid}?confirm={self.org_b['slug']}")[0], 204)
        self.assertEqual(self.b.call("GET", "/api/me")[0], 401)
        uid = self.a.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.owner.call("POST", f"/api/admin/users/{uid}/password", {"password": "nouveau-pass-3"})[0], 200)
        self.assertEqual(self.a.call("GET", "/api/me")[0], 401)
        actions = [e["action"] for e in self.owner.call("GET", "/api/admin/audit")[1]["events"]]
        self.assertIn("org.delete", actions)
        self.assertIn("user.reset_password", actions)

    def test_ai_tests_dispatch(self):
        _, data, _ = self.owner.call("GET", "/api/admin/tests")
        self.assertIn("GITHUB_TOKEN", data["github_error"])
        self.assertTrue(any(p["platform"] == "web" for p in data["personas"]))
        web = next(p["id"] for p in data["personas"] if p["platform"] == "web")
        android = next(p["id"] for p in data["personas"] if p["platform"] == "android")
        self.assertEqual(self.owner.call("POST", "/api/admin/tests", {})[0], 400)
        self.assertEqual(self.owner.call("POST", "/api/admin/tests", {"web": [android]})[0], 400)
        self.assertEqual(self.owner.call("POST", "/api/admin/tests", {"web": [web]})[0], 400)   # no web_url
        self.assertEqual(self.owner.call("POST", "/api/admin/tests", {"android": [android], "brief": "/etc/passwd"})[0], 400)
        self.assertEqual(self.owner.call("POST", "/api/admin/tests", {"android": [android]})[0], 502)   # no token
        with mock.patch.object(github, "dispatch", side_effect=lambda inputs, env: inputs) as sent:
            status, data, _ = self.owner.call("POST", "/api/admin/tests", {"android": [android], "web": [web], "brief": "briefs/fr.md",
                                                                          "web_url": "https://app.exemple.ma", "org_id": self.org_a["id"]})
        self.assertEqual(status, 201, data)
        inputs = sent.call_args[0][0]
        self.assertEqual((inputs["android_personas"], inputs["ios_personas"]), (android, "none"))
        with mock.patch.object(github, "runs", return_value=[]):
            launched = self.owner.call("GET", "/api/admin/tests")[1]["launched"]
        self.assertEqual(launched[0]["org"], "Banque A")
        self.assertEqual(self.a.call("POST", "/api/admin/tests", {"android": [android]})[0], 403)

    def test_github_dispatch_payload(self):
        calls = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def urlopen(req, timeout):
            calls.append((req.get_method(), req.full_url, json.loads(req.data), req.headers["Authorization"]))
            return Resp(b"")
        env = {"GITHUB_TOKEN": "t0k", "GITHUB_REPO": "me/app"}
        github.dispatch({"android_personas": "anna", "evil": "x", "web_url": ""}, env, urlopen)
        method, url, body, auth_header = calls[0]
        self.assertEqual((method, auth_header), ("POST", "Bearer t0k"))
        self.assertTrue(url.endswith("/repos/me/app/actions/workflows/agent-testers.yml/dispatches"))
        self.assertEqual(body, {"ref": "main", "inputs": {"android_personas": "anna"}})

    # Plumbing
    def test_static_files_and_spa_fallback(self):
        c = Client(self.app)
        status, body, headers = c.call("GET", "/app/monitors/3")
        self.assertEqual(status, 200)
        self.assertIn(b"<div id=\"root\">", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(c.call("GET", "/../../etc/passwd")[1], body)
        self.assertEqual(c.call("GET", "/api/nothing")[0], 404)
        self.assertEqual(c.call("DELETE", "/api/login")[0], 405)

    def test_bad_json(self):
        environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/login", "CONTENT_LENGTH": "5", "wsgi.input": io.BytesIO(b"{bad}")}
        out = []
        self.app(environ, lambda status, headers: out.append(status))
        self.assertTrue(out[0].startswith("400"))

    def test_scheduler_round_runs_due_monitors(self):
        _, m, _ = self.add_monitor(self.a)
        self.add_monitor(self.b, paused=True)
        sched = Scheduler(dbm.DB(self.path), every=30)
        sched.round()
        snap = sched.snapshot()
        self.assertEqual((snap["rounds"], snap["checks_last_round"], snap["errors"]), (1, 1, 0))
        sched.round()   # nothing due yet
        self.assertEqual(sched.snapshot()["checks_last_round"], 0)

    def test_cli_init_creates_or_updates_the_owner(self):
        path = os.path.join(self.tmp.name, "other.db")
        with mock.patch("sys.stdout", io.StringIO()):
            cli_main(["init", "--db", path, "--email", "moi@exemple.ma", "--password", PASSWORD])
            cli_main(["init", "--db", path, "--email", "moi@exemple.ma", "--password", "second-pass-4"])
        row = dbm.DB(path).one("SELECT * FROM users")
        self.assertEqual(row["role"], "owner")
        self.assertTrue(auth.verify_password("second-pass-4", row["password"]))
        with self.assertRaises(SystemExit):
            cli_main(["init", "--db", path, "--email", "x@exemple.ma", "--password", "court"])


if __name__ == "__main__":
    unittest.main()
