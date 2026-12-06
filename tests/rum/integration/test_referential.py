"""Referential integrity: every child event (error, resource, action) points at a session and a view of its
own project; children without a parent stay orphans (they never invent a session); trace_id links a resource
to its session and view and can be looked up."""
import time
import uuid

from webapp.rum import integrity
from rum.helpers import ORIGIN_B, RumCase, event, new_id, session_events, view_event

CHILD = ("action", "resource", "error")


class ReferentialTest(RumCase):
    def orphans(self, project):
        """The plan's orphan definition, straight in SQL: children whose session or view does not exist."""
        return self.app.db.all(
            "SELECT e.event_id FROM rum_events e WHERE e.project_id=? AND e.type IN ('action','resource','error') AND ("
            " NOT EXISTS (SELECT 1 FROM rum_sessions s WHERE s.project_id=e.project_id AND s.session_id=e.session_id)"
            " OR (e.view_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM rum_views v WHERE v.project_id=e.project_id"
            " AND v.view_id=e.view_id AND v.session_id=e.session_id)))", (project["id"],))

    def test_children_link_to_their_session_and_view(self):
        sessions = [session_events() for _ in range(5)]
        self.ingest(self.pa, [e for s in sessions for e in s])
        self.assertEqual(self.orphans(self.pa), [])
        for evs in sessions:
            _, data = self.api(self.a, self.pa, f"sessions/{evs[0]['session_id']}")
            view_ids = {v["view_id"] for v in data["views"]}
            for e in data["events"]:
                self.assertEqual(e["session_id"], evs[0]["session_id"])
                self.assertIn(e["view_id"], view_ids)

    def test_child_without_session_is_an_orphan_and_creates_nothing(self):
        lost = event("error", new_id("s_"), new_id("v_"), message="no parent")
        self.assertEqual(self.codes(self.ingest(self.pa, [lost])[1]), {"VALID": 1})
        self.assertEqual([r["event_id"] for r in self.orphans(self.pa)], [lost["event_id"]])
        self.assertIsNone(self.app.db.one("SELECT 1 FROM rum_sessions WHERE project_id=? AND session_id=?",
                                          (self.pa["id"], lost["session_id"])))
        self.assertEqual(self.api(self.a, self.pa, f"sessions/{lost['session_id']}")[0], 404)

    def test_child_with_unknown_view_in_a_real_session_is_an_orphan(self):
        evs = session_events()
        stray = event("resource", evs[0]["session_id"], new_id("v_"), name="GET /x")
        self.ingest(self.pa, evs + [stray])
        self.assertEqual([r["event_id"] for r in self.orphans(self.pa)], [stray["event_id"]])

    def test_view_of_another_session_is_an_orphan(self):
        s1, s2 = session_events(), session_events()
        cross = event("action", s2[0]["session_id"], s1[0]["view_id"])
        self.ingest(self.pa, s1 + s2 + [cross])
        self.assertEqual([r["event_id"] for r in self.orphans(self.pa)], [cross["event_id"]])

    def test_a_parent_in_another_project_does_not_count(self):
        evs = session_events()
        self.ingest(self.pa, evs[:1])                          # the view lives in project A
        child = event("error", evs[0]["session_id"], evs[0]["view_id"])
        self.ingest(self.pb, [child], origin=ORIGIN_B)         # same ids, project B
        self.assertEqual([r["event_id"] for r in self.orphans(self.pb)], [child["event_id"]])
        self.assertEqual(self.orphans(self.pa), [])

    def test_late_view_adopts_earlier_children(self):
        sid, vid = new_id("s_"), new_id("v_")
        early = event("action", sid, vid)
        self.ingest(self.pa, [early])
        self.assertEqual(len(self.orphans(self.pa)), 1)
        self.ingest(self.pa, [view_event(sid, vid)])
        self.assertEqual(self.orphans(self.pa), [])

    def test_children_extend_their_session(self):
        sid, vid = new_id("s_"), new_id("v_")
        v = view_event(sid, vid)
        later = event("error", sid, vid, ts=v["timestamp"] / 1000 + 90)
        self.ingest(self.pa, [v, later])
        _, data = self.api(self.a, self.pa, f"sessions/{sid}")
        self.assertEqual(data["session"]["duration_ms"], 90000)


    def test_data_health_orphan_rate_matches_the_sql_definition(self):
        good = [session_events() for _ in range(3)]                        # 9 linked children
        lost = [event("error", new_id("s_"), new_id("v_")), event("action", new_id("s_"))]
        stray = event("resource", good[0][0]["session_id"], new_id("v_"))  # 12 children, 3 orphans
        self.ingest(self.pa, [e for s in good for e in s] + lost + [stray])
        self.ingest(self.pb, [event("error", new_id("s_"))] * 1, origin=ORIGIN_B)   # B's orphan never counts for A
        self.assertEqual(len(self.orphans(self.pa)), 3)
        integrity.run_all(self.app.db, time.time() + 1)
        _, data = self.health(self.a, self.pa, "summary", range="24h")
        self.assertEqual(data["child_events"], 12)
        self.assertEqual(data["orphan_events"], 3)
        self.assertAlmostEqual(data["orphan_rate"], 25.0)
        _, b = self.health(self.b, self.pb, "summary", range="24h")
        self.assertAlmostEqual(b["orphan_rate"], 100.0)


class TraceLinkTest(RumCase):
    def test_resource_trace_id_is_kept_and_searchable(self):
        trace = uuid.uuid4().hex
        evs = session_events(trace_id=trace)
        self.ingest(self.pa, evs)
        _, data = self.api(self.a, self.pa, "events", trace_id=trace)
        self.assertEqual([e["event_id"] for e in data["events"]], [evs[2]["event_id"]])
        hit = data["events"][0]
        self.assertEqual((hit["type"], hit["session_id"], hit["view_id"]), ("resource", evs[0]["session_id"],
                                                                           evs[0]["view_id"]))

    def test_same_trace_id_in_two_projects_stays_apart(self):
        trace = uuid.uuid4().hex
        self.ingest(self.pa, session_events(trace_id=trace))
        self.ingest(self.pb, session_events(trace_id=trace), origin=ORIGIN_B)
        _, a = self.api(self.a, self.pa, "events", trace_id=trace)
        _, b = self.api(self.b, self.pb, "events", trace_id=trace)
        self.assertEqual(len(a["events"]), 1)
        self.assertEqual(len(b["events"]), 1)
        self.assertNotEqual(a["events"][0]["event_id"], b["events"][0]["event_id"])

    def test_malformed_trace_id_is_rejected(self):
        for bad in ("ABCDEF" * 6, "0af7651916cd43dd8448eb211c80319", "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"):
            with self.subTest(trace=bad):
                self.assertEqual(self.codes(self.ingest(self.pa, [event("resource", trace_id=bad)])[1]),
                                 {"ERR_SCHEMA": 1})
