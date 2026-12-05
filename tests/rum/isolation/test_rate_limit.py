"""Burst and rate limit smoke test: one tenant flooding the collector is throttled cleanly (ERR_RATE_LIMIT,
counted, nothing stored past the limit) while another tenant sending at the same time keeps 100 % acceptance."""
import threading

from rum.helpers import ORIGIN_B, RumCase, event


class RateLimitTest(RumCase):
    BURST, PER_MIN = 50, 60

    def setUp(self):
        super().setUp()
        self.app.db.run("UPDATE rum_projects SET rate_per_min=?, burst=? WHERE id=?", (self.PER_MIN, self.BURST,
                                                                                      self.pa["id"]))

    def test_burst_on_a_does_not_touch_b(self):
        a_totals, b_totals = {}, {}

        def flood_a():
            for _ in range(10):                      # 10 x 20 = 200 events, 4x the burst
                for code, n in self.codes(self.ingest(self.pa, [event("action") for _ in range(20)])[1]).items():
                    a_totals[code] = a_totals.get(code, 0) + n

        def steady_b():
            for _ in range(10):
                for code, n in self.codes(self.ingest(self.pb, [event("action") for _ in range(5)],
                                                      origin=ORIGIN_B)[1]).items():
                    b_totals[code] = b_totals.get(code, 0) + n
        threads = [threading.Thread(target=flood_a), threading.Thread(target=steady_b)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)

        self.assertEqual(sum(a_totals.values()), 200)
        self.assertGreaterEqual(a_totals.get("VALID", 0), self.BURST)
        self.assertLess(a_totals.get("VALID", 0), self.BURST + 10)   # a few tokens may refill during the run
        self.assertEqual(set(a_totals), {"VALID", "ERR_RATE_LIMIT"})
        self.assertEqual(b_totals, {"VALID": 50})

        stored = self.app.db.one("SELECT COUNT(*) AS n FROM rum_events WHERE project_id=?", (self.pa["id"],))["n"]
        self.assertEqual(stored, a_totals["VALID"])

    def test_throttled_events_show_up_in_data_health(self):
        self.ingest(self.pa, [event("action") for _ in range(self.BURST + 30)])
        self.flush()
        status, data = self.health(self.a, self.pa, "summary", range="24h")
        self.assertEqual(status, 200, data)
        reasons = {r["code"]: r["count"] for r in data["drop_reasons"]}
        self.assertEqual(data["accepted"] + data["dropped"], self.BURST + 30)
        self.assertGreaterEqual(reasons.get("ERR_RATE_LIMIT", 0), 30 - 2)
        self.assertEqual(set(reasons), {"ERR_RATE_LIMIT"})
        _, b = self.health(self.b, self.pb, "summary", range="24h")
        self.assertEqual(b["dropped"], 0)

    def test_throttled_answer_is_still_202(self):
        """The SDK must not retry in a loop: a throttled batch is accepted for counting, not an HTTP error."""
        status, data = self.ingest(self.pa, [event("action") for _ in range(self.BURST + 1)])
        self.assertEqual(status, 202)
        self.assertEqual(self.codes(data).get("ERR_RATE_LIMIT"), 1)
