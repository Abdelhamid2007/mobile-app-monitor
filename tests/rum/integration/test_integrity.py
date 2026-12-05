"""The 15-minute integrity job: orphan detection, orphan rate, field completeness, contiguous windows."""
import time
import unittest

from .dh_fixture import DataHealthCase, event
from webapp.rum import integrity
from webapp.scheduler import Scheduler

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"


class Integrity(DataHealthCase):
    def test_orphans_and_completeness_on_a_known_set(self):
        self.ingest(self.pa, [
            event("view", session="s1", view="v1", user_id="u1", release="1.2", trace_id=TRACE),
            event("action", session="s1", view="v1", user_id="u1", release="1.2"),
            event("resource", session="s1", view="v1", trace_id=TRACE),
            event("error", session="s1", view=None),                  # no view: linked by its session only
            event("error", session="nosession", view="v1"),           # session missing: orphan
            event("action", session="s1", view="v-missing"),          # view missing: orphan
            event("resource", session="s2", view="v2", app_version="1.3"),   # child before any view of s2: orphan
        ])
        now = time.time() + 1
        row = integrity.compute(self.app.db, self.pa["id"], now - 900, now)
        self.assertEqual((row["child_events"], row["orphan_events"]), (6, 3))
        self.assertEqual((row["valid_events"], row["with_user_id"], row["with_release"], row["with_trace_id"]), (7, 2, 3, 2))
        self.assertEqual(integrity.rates([row])["orphan_rate"], 50.0)
        self.assertEqual(integrity.rates([row])["completeness"],
                         {"user_id": round(200 / 7, 2), "release": round(300 / 7, 2), "trace_id": round(200 / 7, 2)})
        # the view of s2 arrives later: its child stays counted as orphan in the stored window, but not in a new one
        self.ingest(self.pa, [event("view", session="s2", view="v2")])
        again = integrity.measure(self.app.db, self.pa["id"], now - 900, now)
        self.assertEqual(again["orphan_events"], 2)
        stored = self.app.db.one("SELECT orphan_events FROM rum_integrity WHERE project_id=?", (self.pa["id"],))
        self.assertEqual(stored["orphan_events"], 3)

    def test_other_projects_do_not_count(self):
        self.ingest(self.pb, [event("error", session="x", view="y", url="https://shop-b.ma/")])
        self.ingest(self.pa, [event("view", session="x", view="y")])
        now = time.time() + 1
        self.assertEqual(integrity.measure(self.app.db, self.pa["id"], now - 900, now)["orphan_events"], 0)
        self.assertEqual(integrity.measure(self.app.db, self.pb["id"], now - 900, now)["orphan_events"], 1)

    def test_run_all_windows_follow_each_other(self):
        t = time.time()
        self.app.rum_clock = lambda: t + 0.5
        self.ingest(self.pa, [event("view", ts=t), event("error", session="ghost", ts=t)])
        self.assertEqual(integrity.run_all(self.app.db, t + 1), 2)            # both projects
        self.app.rum_clock = lambda: t + 1.5                                    # received during the 2nd window
        self.ingest(self.pa, [event("action", ts=t)])
        integrity.run_all(self.app.db, t + 2)
        rows = self.app.db.all("SELECT * FROM rum_integrity WHERE project_id=? ORDER BY window_end", (self.pa["id"],))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["window_start"], t + 1 - integrity.EVERY)
        self.assertEqual(rows[1]["window_start"], rows[0]["window_end"])
        total = integrity.rates(rows)
        self.assertEqual((total["child_events"], total["orphan_events"], total["valid_events"]), (2, 1, 3))
        s = self.health(self.a, self.pa, "summary")[1]
        self.assertEqual((s["orphan_rate"], s["child_events"]), (50.0, 2))

    def test_purge_after_30_days(self):
        old = time.time() - 31 * 86400
        db = self.app.db
        db.run("INSERT INTO rum_integrity (project_id, window_start, window_end, computed_at) VALUES (?,?,?,?)",
               (self.pa["id"], old - 900, old, old))
        db.run("INSERT INTO rum_health_minute VALUES (?,?,?,?,?,?)", (self.pa["id"], int(old // 60) * 60, "", "accepted", "", 3))
        integrity.run_all(db)
        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM rum_integrity WHERE window_end < ?", (old + 1,))["n"], 0)
        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM rum_health_minute")["n"], 0)

    def test_scheduler_runs_it_every_15_minutes(self):
        sched = Scheduler(self.app.db, env={})
        self.ingest(self.pa, [event("view")])
        t = time.time()
        sched.round(now=t)
        sched.round(now=t + 60)                 # too early: no new window
        n = lambda: self.app.db.one("SELECT COUNT(*) AS n FROM rum_integrity WHERE project_id=?", (self.pa["id"],))["n"]  # noqa: E731
        self.assertEqual(n(), 1)
        sched.round(now=t + integrity.EVERY)
        self.assertEqual(n(), 2)
        self.assertEqual(sched.snapshot()["last_integrity"], t + integrity.EVERY)


if __name__ == "__main__":
    unittest.main()
