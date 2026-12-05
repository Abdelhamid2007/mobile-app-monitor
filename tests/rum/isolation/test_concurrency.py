"""Concurrent session isolation: parallel batches over 150 session_ids, through a real threaded HTTP server,
end with every event in its own session and exact counts."""
import json
import random
import threading
import urllib.request
from collections import defaultdict

from rum.helpers import ORIGIN_A, ORIGIN_B, RumCase, event, new_id, serve, view_event

SESSIONS, THREADS, EVENTS_PER_SESSION = 150, 20, 6


class ConcurrencyTest(RumCase):
    def setUp(self):
        super().setUp()
        # Generous limits: this test is about isolation, not throttling
        for p in (self.pa, self.pb):
            self.app.db.run("UPDATE rum_projects SET rate_per_min=?, burst=? WHERE id=?", (100_000, 100_000, p["id"]))
        self.base, stop = serve(self.app)
        self.addCleanup(stop)

    def post(self, project, origin, events):
        req = urllib.request.Request(f"{self.base}{self.COLLECT}?key={project['api_key']}",
                                     data=json.dumps({"events": events}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Origin": origin})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())

    def test_parallel_batches_never_cross_sessions(self):
        rng = random.Random(7)
        expected = {}                       # (project, session_id) -> {event_id: user_id}
        all_events = []
        for i in range(SESSIONS):
            project, origin = (self.pa, ORIGIN_A) if i % 3 else (self.pb, ORIGIN_B)
            sid, vid, uid = f"s_{i:04d}", new_id("v_"), f"user-{i}"
            evs = [view_event(sid, vid, user_id=uid)] + [
                event(rng.choice(("action", "resource", "error")), sid, vid, user_id=uid, seq=n)
                for n in range(EVENTS_PER_SESSION - 1)]
            expected[(project["id"], sid)] = {e["event_id"]: uid for e in evs}
            all_events += [(project, origin, e) for e in evs]
        rng.shuffle(all_events)             # every batch mixes many sessions

        batches = defaultdict(list)         # (project, chunk) -> events
        for n, (project, origin, ev) in enumerate(all_events):
            batches[(project["id"], origin, n // 25)].append(ev)
        projects = {self.pa["id"]: self.pa, self.pb["id"]: self.pb}
        jobs = list(batches.items())
        errors, totals, lock = [], defaultdict(int), threading.Lock()
        start = threading.Barrier(THREADS)

        def worker(chunk):
            start.wait()
            for (pid, origin, _), evs in chunk:
                try:
                    status, data = self.post(projects[pid], origin, evs)
                    with lock:
                        for code, n in self.codes(data).items():
                            totals[code] += n
                except Exception as e:      # collected, the main thread fails the test
                    with lock:
                        errors.append(repr(e))
        threads = [threading.Thread(target=worker, args=(jobs[i::THREADS],)) for i in range(THREADS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        self.assertEqual(errors, [])
        self.assertEqual(dict(totals), {"VALID": SESSIONS * EVENTS_PER_SESSION})

        db = self.app.db
        rows = db.all("SELECT project_id, session_id, event_id, user_id FROM rum_events")
        self.assertEqual(len(rows), SESSIONS * EVENTS_PER_SESSION)
        got = defaultdict(dict)
        for r in rows:
            got[(r["project_id"], r["session_id"])][r["event_id"]] = r["user_id"]
        self.assertEqual(dict(got), expected)
        sessions = db.all("SELECT project_id, session_id, user_id FROM rum_sessions")
        self.assertEqual(len(sessions), SESSIONS)
        for s in sessions:
            self.assertEqual(s["user_id"], f"user-{int(s['session_id'][2:])}", dict(s))
        # The query API agrees, per tenant
        for project, client in ((self.pa, self.a), (self.pb, self.b)):
            mine = {sid for (pid, sid) in expected if pid == project["id"]}
            for sid in sorted(mine)[:10]:
                _, data = self.api(client, project, f"sessions/{sid}")
                self.assertEqual({e["event_id"] for e in data["events"]}, set(expected[(project["id"], sid)]))
