"""Smoke test of the RUM core: a project, a batch classified event by event, the query API scoped to its client.

The full RUM suite (validation rules, maths, isolation, E2E) lives in tests/rum/."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_webapp import PASSWORD, Client  # noqa: E402
from webapp import auth  # noqa: E402
from webapp.server import App  # noqa: E402


class RumCoreSmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = App(os.path.join(self.tmp.name, "app.db"), env={}, secure_cookies=False)
        self.app.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                        ("owner@test.ma", "Owner", "owner", auth.hash_password(PASSWORD), time.time()))
        owner = Client(self.app)
        owner.login("owner@test.ma")
        for name, email in (("Boutique A", "a@a.ma"), ("Boutique B", "b@b.ma")):
            owner.call("POST", "/api/admin/orgs", {"name": name, "admin_email": email, "admin_password": PASSWORD})
        self.a, self.b = Client(self.app, "10.0.0.2"), Client(self.app, "10.0.0.3")
        self.a.login("a@a.ma")
        self.b.login("b@b.ma")
        status, self.project, _ = self.a.call("POST", "/api/projects", {"name": "Boutique", "allowed_domains": ["shop.ma"]})
        self.assertEqual(status, 201)

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, events, origin="https://shop.ma", key=None):
        c = Client(self.app)
        c.headers = {"HTTP_ORIGIN": origin}
        return c.call("POST", "/rum/v1/collect?key=" + (key or self.project["api_key"]), {"sdk": {"version": "1.0.0"}, "events": events})

    def test_batch_is_classified_and_stored(self):
        now = time.time() * 1000
        status, data, headers = self.send([
            {"event_id": "e1", "session_id": "s1", "view_id": "v1", "type": "view", "timestamp": now, "vitals": {"lcp": 1200}},
            {"event_id": "e2", "session_id": "s1", "view_id": "v1", "type": "error", "timestamp": now, "message": "boom"},
            {"event_id": "e2", "session_id": "s1", "view_id": "v1", "type": "error", "timestamp": now},
            {"event_id": "e3", "session_id": "s1", "type": "action", "timestamp": now, "vitals": {"cls": 11}},
            {"event_id": "e4", "session_id": "s1", "type": "action", "timestamp": now + 25 * 3600e3},
        ])
        self.assertEqual(status, 202)
        self.assertEqual(data["results"], ["VALID", "VALID", "ERR_DUPLICATE", "ERR_SCHEMA", "ERR_CLOCK_SKEW"])
        self.assertEqual(headers["Access-Control-Allow-Origin"], "https://shop.ma")
        self.assertEqual(self.send([{"event_id": "x", "session_id": "s", "type": "view", "timestamp": now}],
                                   origin="https://evil.example")[1]["results"], ["ERR_DOMAIN"])
        pid = self.project["id"]
        sessions = self.a.call("GET", f"/api/projects/{pid}/sessions")[1]["sessions"]
        self.assertEqual([(s["session_id"], s["views"], s["errors"]) for s in sessions], [("s1", 1, 1)])
        self.assertEqual(self.a.call("GET", f"/api/projects/{pid}/vitals")[1]["vitals"]["lcp"]["p75"], 1200)

    def test_other_client_gets_404_and_unknown_key_401(self):
        pid = self.project["id"]
        for path in ("", "/sessions", "/events", "/errors", "/vitals", "/sessions/s1"):
            self.assertEqual(self.b.call("GET", f"/api/projects/{pid}{path}")[0], 404, path)
        self.assertEqual(self.send([{"event_id": "e"}], key="rum_nope")[0], 401)

    def test_sdk_is_served(self):
        status, body, headers = Client(self.app).call("GET", "/rum/v1/rum.js")
        self.assertEqual(status, 200)
        self.assertIn(b"MAMRum", body)
        self.assertTrue(headers["Content-Type"].startswith("application/javascript"))


if __name__ == "__main__":
    unittest.main()
