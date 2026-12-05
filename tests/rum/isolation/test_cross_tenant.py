"""Multi-tenant isolation: a session_id never crosses projects, and no API of project A answers project B's users."""
from rum.helpers import ORIGIN_B, Client, RumCase, event, new_id, session_events, view_event


class CrossTenantIngestTest(RumCase):
    def test_b_key_with_a_session_id_never_merges_into_a(self):
        sid = new_id("s_")
        a_events = session_events(sid, user_id="alice-A")
        self.assertEqual(self.codes(self.ingest(self.pa, a_events)[1]), {"VALID": 4})
        # Same session_id and view_id, B's key: B gets its own session, A's is untouched
        intruder = [view_event(sid, a_events[0]["view_id"], user_id="mallory-B", url=ORIGIN_B + "/"),
                    event("error", sid, a_events[0]["view_id"], user_id="mallory-B", message="injected")]
        self.assertEqual(self.codes(self.ingest(self.pb, intruder, origin=ORIGIN_B)[1]), {"VALID": 2})

        _, a = self.api(self.a, self.pa, f"sessions/{sid}")
        self.assertEqual(sorted(e["event_id"] for e in a["events"]), sorted(e["event_id"] for e in a_events))
        self.assertEqual(a["session"]["user_id"], "alice-A")
        _, errs = self.api(self.a, self.pa, "errors")
        self.assertNotIn("injected", [g["message"] for g in errs["errors"]])
        self.assertEqual(len(a["views"]), 1)
        self.assertEqual(a["views"][0]["url"], a_events[0]["url"])

        _, b = self.api(self.b, self.pb, f"sessions/{sid}")
        self.assertEqual(sorted(e["event_id"] for e in b["events"]), sorted(e["event_id"] for e in intruder))
        self.assertEqual(b["session"]["user_id"], "mallory-B")

    def test_a_key_from_b_origin_is_refused(self):
        status, data = self.ingest(self.pa, [event("action")], origin=ORIGIN_B)
        self.assertEqual(self.codes(data), {"ERR_DOMAIN": 1})


class IdorTest(RumCase):
    """Project B's users get 403/404 on everything that belongs to project A, and learn nothing from it."""

    def setUp(self):
        super().setUp()
        self.sid = new_id("s_")
        self.events = session_events(self.sid)
        self.assertEqual(self.ingest(self.pa, self.events)[0], 202)
        self.flush()

    def paths(self):
        p = f"{self.PROJECTS}/{self.pa['id']}"
        h = f"/api/projects/{self.pa['id']}/data-health"
        return [p, f"{p}/sessions", f"{p}/sessions/{self.sid}", f"{p}/events", f"{p}/events?session_id={self.sid}",
                f"{p}/errors", f"{p}/vitals", f"{h}/summary?range=24h", f"{h}/timeseries?range=7d", f"{h}/samples"]

    def test_owner_of_a_can_read_everything(self):
        for path in self.paths():
            with self.subTest(path=path):
                self.assertEqual(self.a.call("GET", path)[0], 200, path)

    def test_b_gets_404_or_403_on_every_a_endpoint(self):
        for path in self.paths():
            with self.subTest(path=path):
                status, body, _ = self.b.call("GET", path)
                self.assertIn(status, (403, 404), path)
                self.assertNotIn(self.sid, str(body))

    def test_b_member_too(self):
        status, data, _ = self.b.call("POST", "/api/team", {"email": "membre@b.ma", "name": "Membre", "role": "member",
                                                            "password": "correct-horse-1"})
        self.assertIn(status, (200, 201), data)
        member = Client(self.app, "10.0.0.4")
        self.assertEqual(member.login("membre@b.ma")[0], 200)
        for path in self.paths():
            with self.subTest(path=path):
                self.assertIn(member.call("GET", path)[0], (403, 404))

    def test_b_cannot_change_a_project(self):
        p = f"{self.PROJECTS}/{self.pa['id']}"
        for method, path, body in (("PUT", p, {"name": "pwned", "allowed_domains": ["evil.com"]}),
                                   ("DELETE", p, None), ("POST", f"{p}/key", {})):
            with self.subTest(method=method, path=path):
                self.assertIn(self.b.call(method, path, body)[0], (403, 404))
        _, mine, _ = self.a.call("GET", p)
        self.assertEqual(mine["api_key"], self.pa["api_key"])
        self.assertNotIn("evil.com", mine["allowed_domains"])

    def test_project_list_only_shows_own_projects(self):
        _, data, _ = self.b.call("GET", self.PROJECTS)
        ids = [p["id"] for p in data["projects"]]
        self.assertIn(self.pb["id"], ids)
        self.assertNotIn(self.pa["id"], ids)

    def test_anonymous_gets_401(self):
        for path in self.paths():
            with self.subTest(path=path):
                self.assertEqual(self.public.call("GET", path)[0], 401)

    def test_a_rotated_key_stops_working_at_once(self):
        _, p, _ = self.a.call("POST", f"{self.PROJECTS}/{self.pa['id']}/key", {})
        self.assertNotEqual(p["api_key"], self.pa["api_key"])
        self.assertEqual(self.ingest(self.pa, [event("action")])[0], 401)
        self.assertEqual(self.ingest(self.pa, [event("action")], key=p["api_key"])[0], 202)

    def test_unknown_and_malformed_ids(self):
        for pid in ("999999", "0", "-1", "abc", "1%20OR%201=1"):
            with self.subTest(pid=pid):
                self.assertIn(self.a.call("GET", f"/api/projects/{pid}/data-health/summary?range=24h")[0], (400, 404))

    def test_staff_must_pick_the_org(self):
        path = f"/api/projects/{self.pa['id']}/data-health/summary?range=24h"
        self.assertEqual(self.owner.call("GET", path)[0], 400)
        self.assertEqual(self.owner.call("GET", f"{path}&org={self.org_a['id']}")[0], 200)
        self.assertEqual(self.owner.call("GET", f"{path}&org={self.org_b['id']}")[0], 404)
