"""The website monitor: checks against a local server, history, incidents and alerts."""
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
from monitor import alerts, checks, cli, config  # noqa: E402
from monitor.store import Store  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(1.5)
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        code = 500 if self.path == "/error" else 404 if self.path == "/missing" else 200
        body = "<html><body>Bienvenue chez nous</body></html>".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def monitor(path, **extra):
    return config.parse({"monitors": [dict({"id": "m", "url": URL + path}, **extra)]})["monitors"][0]


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global URL
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        URL = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def test_page_up(self):
        r = checks.check_http(monitor("/ok", keyword="Bienvenue"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["status"], 200)
        self.assertIsInstance(r["ms"], int)
        self.assertIsNone(r["ssl_days"])   # plain http

    def test_redirect_is_followed(self):
        r = checks.check_http(monitor("/redirect"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["status"], 200)

    def test_server_error_and_not_found_fail_with_their_code(self):
        for path, code in (("/error", 500), ("/missing", 404)):
            r = checks.check_http(monitor(path))
            self.assertFalse(r["ok"])
            self.assertEqual(r["status"], code)
            self.assertIn(f"code HTTP {code}", r["error"])

    def test_expected_range_can_accept_404(self):
        self.assertTrue(checks.check_http(monitor("/missing", expect_status=[200, 404]))["ok"])

    def test_missing_keyword_fails(self):
        r = checks.check_http(monitor("/ok", keyword="Promotion"))
        self.assertFalse(r["ok"])
        self.assertIn("Promotion", r["error"])

    def test_timeout(self):
        r = checks.check_http(monitor("/slow", timeout_seconds=0.3))
        self.assertFalse(r["ok"])
        self.assertIn("pas de réponse", r["error"])

    def test_unreachable_port(self):
        r = checks.check_http(config.parse({"monitors": [{"id": "x", "url": "http://127.0.0.1:1/"}]})["monitors"][0])
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"].startswith("connexion impossible"), r["error"])


class Config(unittest.TestCase):
    def test_defaults(self):
        cfg = config.parse({"monitors": [{"id": "a", "url": "https://a.ma"}]})
        m = cfg["monitors"][0]
        self.assertEqual((m["interval_minutes"], m["name"], m["expect_status"]), (5, "a", [200, 399]))
        self.assertEqual(cfg["alerts"]["failures_before_alert"], 2)

    def test_example_file_is_valid(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config.load(os.path.join(root, "monitors.example.json"))

    def test_errors(self):
        bad = [{}, {"monitors": [{"id": "A b", "url": "https://a.ma"}]},
               {"monitors": [{"id": "a", "url": "ftp://a.ma"}]},
               {"monitors": [{"id": "a", "url": "https://a.ma"}, {"id": "a", "url": "https://b.ma"}]},
               {"monitors": [{"id": "a", "url": "https://a.ma", "interval_minutes": 0}]},
               {"monitors": [{"id": "a", "url": "https://a.ma", "expect_status": [500, 200]}]},
               {"monitors": [], "alerts": {"failures_before_alert": 0}}]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(config.ConfigError):
                config.parse(data)


OK = {"ok": True, "status": 200, "ms": 120, "error": "", "ssl_days": 90.0}
KO = {"ok": False, "status": 500, "ms": 80, "error": "code HTTP 500 (attendu entre 200 et 399)", "ssl_days": None}


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "m.db"))
        self.m = config.parse({"monitors": [{"id": "site", "name": "Site", "url": "https://a.ma"}]})["monitors"][0]

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def record(self, result, ts, threshold=2):
        self.store.add_check("site", result, ts)
        return alerts.evaluate(self.store, self.m, result, ts, threshold, "UTC")

    def test_incident_opens_after_two_failures_and_closes_once(self):
        self.assertEqual(self.record(OK, 0), [])
        self.assertEqual(self.record(KO, 300), [])          # one failure: no alert yet
        down = self.record(KO, 600)
        self.assertEqual(len(down), 1)
        self.assertIn("ALERTE", down[0][0])
        self.assertIn("code HTTP 500", down[0][1])
        self.assertEqual(self.store.open_incident("site")["started"], 300)
        self.assertEqual(self.record(KO, 900), [])          # still down: no second alert
        up = self.record(OK, 1200)
        self.assertEqual(len(up), 1)
        self.assertIn("RÉTABLI", up[0][0])
        self.assertIn("Panne de 15 min", up[0][1])
        self.assertIsNone(self.store.open_incident("site"))
        self.assertEqual(self.record(OK, 1500), [])

    def test_isolated_failure_never_alerts(self):
        for ts, r in enumerate((OK, KO, OK, KO, OK)):
            self.assertEqual(self.record(r, ts * 300), [])

    def test_threshold_of_one(self):
        self.assertEqual(len(self.record(KO, 0, threshold=1)), 1)

    def test_ssl_reminder_once_a_day(self):
        soon = dict(OK, ssl_days=5.2)
        first = self.record(soon, 0)
        self.assertEqual(len(first), 1)
        self.assertIn("expire dans 5 jour", first[0][1])
        self.assertEqual(self.record(soon, 3600), [])
        self.assertEqual(len(self.record(soon, 86400)), 1)

    def test_uptime_and_times(self):
        for i in range(10):
            self.store.add_check("site", KO if i == 0 else dict(OK, ms=100 + i), 1000 + i)
        s = self.store.stats("site", 0, 2000)
        self.assertEqual((s["checks"], s["passed"], s["uptime"]), (10, 9, 90.0))
        self.assertEqual(s["avg_ms"], 105)
        self.assertEqual(s["p95_ms"], 109)
        self.assertIsNone(self.store.stats("site", 5000, 6000)["uptime"])


class Cli(unittest.TestCase):
    def test_check_runs_only_what_is_due_and_alerts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(os.path.join(tmp, "m.db"))
            cfg = config.parse({"monitors": [{"id": "a", "url": "https://a.ma", "interval_minutes": 5},
                                             {"id": "b", "url": "https://b.ma", "interval_minutes": 60}],
                                "alerts": {"failures_before_alert": 2, "email_to": ["ops@a.ma"]}})
            fake = mock.Mock(side_effect=lambda m: KO if m["id"] == "a" else OK)
            with mock.patch.object(alerts, "dispatch") as dispatch, mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(len(cli.run_checks(cfg, store, now=0, check=fake)), 2)
                self.assertEqual(cli.run_checks(cfg, store, now=60, check=fake), [])      # nothing due
                self.assertEqual([m for m, _ in cli.run_checks(cfg, store, now=300, check=fake)], ["a"])
            sent = [c.args[0] for c in dispatch.call_args_list if c.args[0]]
            self.assertEqual(len(sent), 1)
            self.assertIn("ALERTE", sent[0][0][0])
            out = io.StringIO()
            cli.status(cfg, store, now=400, stream=out)
            self.assertIn("EN PANNE", out.getvalue())
            self.assertIn("0 %", out.getvalue())
            store.close()

    def test_invalid_config_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "c.json")
            with open(path, "w") as f:
                json.dump({"monitors": [{"id": "a"}]}, f)
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["check", "--config", path, "--db", os.path.join(tmp, "m.db")]), 2)


class Channels(unittest.TestCase):
    def test_email(self):
        env = {"SMTP_HOST": "smtp.example.ma", "SMTP_USER": "u", "SMTP_PASSWORD": "p", "SMTP_FROM": "alertes@example.ma"}
        with mock.patch("smtplib.SMTP") as smtp:
            self.assertTrue(alerts.send_email("ALERTE : Site", "texte", ["ops@example.ma"], env))
        conn = smtp.return_value.__enter__.return_value
        conn.starttls.assert_called_once()
        conn.login.assert_called_once_with("u", "p")
        msg = conn.send_message.call_args[0][0]
        self.assertEqual(msg["Subject"], "[mobile-app-monitor] ALERTE : Site")
        self.assertEqual(msg["To"], "ops@example.ma")

    def test_nothing_configured_sends_nothing(self):
        self.assertFalse(alerts.send_email("s", "t", ["a@b.ma"], {}))
        self.assertFalse(alerts.send_whatsapp("t", ["+212600000000"], {}))

    def test_whatsapp_text_and_template(self):
        env = {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_ID": "123"}
        resp = mock.MagicMock()
        resp.__enter__.return_value.status = 200
        opener = mock.Mock(return_value=resp)
        self.assertTrue(alerts.send_whatsapp("ALERTE\nCause", ["+212600000000"], env, urlopen=opener))
        req = opener.call_args[0][0]
        self.assertEqual(req.full_url, "https://graph.facebook.com/v26.0/123/messages")
        self.assertEqual(req.get_header("Authorization"), "Bearer tok")
        body = json.loads(req.data)
        self.assertEqual((body["type"], body["to"], body["text"]["body"]), ("text", "+212600000000", "ALERTE\nCause"))
        tpl = alerts.whatsapp_payload("+212600000000", "ALERTE\nCause", dict(env, WHATSAPP_TEMPLATE="alerte_site"))
        self.assertEqual(tpl["template"]["name"], "alerte_site")
        self.assertEqual(tpl["template"]["language"]["code"], "fr")
        self.assertEqual(tpl["template"]["components"][0]["parameters"][0]["text"], "ALERTE · Cause")

    def test_duration(self):
        self.assertEqual([alerts.duration(s) for s in (60, 3600 + 300, 2 * 86400 + 3 * 3600)],
                         ["1 min", "1 h 05", "2 j 3 h"])


if __name__ == "__main__":
    unittest.main()
