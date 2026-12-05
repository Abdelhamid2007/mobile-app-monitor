"""Status page, monthly report and the run loop of the monitor."""
import argparse
import calendar
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from monitor import cli, config, report  # noqa: E402
from monitor.store import Store  # noqa: E402

OK = {"ok": True, "status": 200, "ms": 200, "error": "", "ssl_days": 60.0}
KO = {"ok": False, "status": 503, "ms": None, "error": "code HTTP 503", "ssl_days": None}
CFG = config.parse({"monitors": [{"id": "site", "name": "Site <vitrine>", "url": "https://a.ma"},
                                 {"id": "api", "name": "API", "url": "https://api.a.ma"}],
                    "alerts": {"timezone": "UTC"}})
DEC = calendar.timegm((2026, 12, 1, 0, 0, 0))


class Reports(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "m.db"))
        for i in range(100):                      # site: 100 checks in December, 2 failed
            self.store.add_check("site", KO if i in (10, 11) else OK, DEC + i * 3600)
        self.store.end_incident(self.store.start_incident("site", DEC + 10 * 3600, "code HTTP 503"), DEC + 12 * 3600)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_month_bounds(self):
        self.assertEqual(report.month_bounds("2026-12"), (DEC, calendar.timegm((2027, 1, 1, 0, 0, 0))))
        self.assertEqual(cli.last_month(DEC + 5), "2026-11")
        self.assertEqual(cli.last_month(calendar.timegm((2027, 1, 3, 0, 0, 0))), "2026-12")

    def test_monthly_report(self):
        html = report.monthly_report(CFG, self.store, "2026-12", client="Banque X", sla=99.5)
        self.assertIn("Rapport de disponibilité, décembre 2026, Banque X", html)
        self.assertIn("Site &lt;vitrine&gt;", html)          # escaped
        self.assertNotIn("<vitrine>", html)
        self.assertIn("98,00 %", html)                     # 98 of 100 checks
        self.assertIn("non atteint", html)
        self.assertIn("2 h 00", html)                      # incident length
        self.assertIn("code HTTP 503", html)
        self.assertIn("<td>API</td><td class=\"num\">-</td>", html)   # no data for the API

    def test_status_page(self):
        now = DEC + 100 * 3600
        html = report.status_page(CFG, self.store, now=now, days=30)
        self.assertIn("Tous les services fonctionnent normalement", html)
        self.assertEqual(html.count("class=\"bars\""), 2)
        self.assertIn("résolu après 2 h 00", html)
        self.store.start_incident("api", now - 600, "DNS")
        html = report.status_page(CFG, self.store, now=now, days=30)
        self.assertIn("Incident en cours : API", html)
        self.assertIn("en cours", html)

    def test_write_is_atomic_and_makes_folders(self):
        out = os.path.join(self.tmp.name, "a", "b", "index.html")
        report.write(out, "x")
        with open(out) as f:
            self.assertEqual(f.read(), "x")
        self.assertFalse(os.path.exists(out + ".tmp"))


class RunLoop(unittest.TestCase):
    def test_rounds_reload_config_and_write_status_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, page = os.path.join(tmp, "monitors.json"), os.path.join(tmp, "status", "index.html")
            with open(path, "w") as f:
                json.dump({"monitors": [{"id": "a", "url": "https://a.ma", "interval_minutes": 1}]}, f)
            store = Store(os.path.join(tmp, "m.db"))
            args = argparse.Namespace(config=path, db=os.path.join(tmp, "m.db"), every=60, status_page=page, title="État")
            clock = iter(range(0, 10_000, 30))
            sleeps = []
            with mock.patch.object(cli, "run_checks") as run, mock.patch("sys.stdout", io.StringIO()):
                cli.run_forever(args, config.load(path), store, sleep=sleeps.append,
                                clock=lambda: next(clock), rounds=3)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(sleeps, [30, 30])            # 60 s minus the 30 s the round took
            self.assertTrue(os.path.exists(page))
            store.close()

    def test_a_failing_round_does_not_stop_the_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "monitors.json")
            with open(path, "w") as f:
                json.dump({"monitors": []}, f)
            store = Store(os.path.join(tmp, "m.db"))
            args = argparse.Namespace(config=path, db=os.path.join(tmp, "m.db"), every=60, status_page="", title="")
            with mock.patch.object(cli, "run_checks", side_effect=RuntimeError("boom")) as run, \
                    mock.patch("sys.stderr", io.StringIO()) as err:
                cli.run_forever(args, config.load(path), store, sleep=lambda s: None, rounds=2)
            self.assertEqual(run.call_count, 2)
            self.assertIn("boom", err.getvalue())
            store.close()

    def test_cli_report_and_bad_month(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "monitors.json")
            with open(path, "w") as f:
                json.dump({"monitors": [{"id": "a", "url": "https://a.ma"}]}, f)
            db, out = os.path.join(tmp, "m.db"), os.path.join(tmp, "r.html")
            with mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(cli.main(["report", "--config", path, "--db", db, "--month", "2026-11", "--out", out]), 0)
            self.assertTrue(os.path.exists(out))
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["report", "--config", path, "--db", db, "--month", "nov"]), 2)


if __name__ == "__main__":
    unittest.main()
