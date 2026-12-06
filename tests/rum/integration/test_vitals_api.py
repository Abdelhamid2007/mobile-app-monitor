"""Math accuracy end to end: known synthetic page loads and sessions go through the collector, and the
query API's p75 / p95 equal the hand-computed values."""
import time

from rum.helpers import RumCase, event, new_id, view_event

LCP = [2500, 1200, 8000, 1800, 3000, 2100, 5200, 1500, 4000, 2600]     # p75 3750, p95 6740
CLS = [0.3, 0, 0.05, 0.25, 0.01, 0.1, None, None, None, None]          # p75 0.2125, p95 0.2875 (None = not measured)
INP = [50, 80, 120, 200, 350, 500, 800, None, None, None]              # p75 425, p95 710
DURATIONS_S = [10, 20, 30, 40]                                         # p75 32 500 ms, p95 38 500 ms


class VitalsApiTest(RumCase):
    def setUp(self):
        super().setUp()
        t0 = time.time() - 3600
        events = []
        for i, lcp in enumerate(LCP):
            vitals = {"lcp": lcp, "fcp": lcp / 2, "ttfb": 100 + i}
            if CLS[i] is not None:
                vitals["cls"] = CLS[i]
            if INP[i] is not None:
                vitals["inp"] = INP[i]
            sid = new_id("s_")
            events.append(view_event(sid, ts=t0 + i, vitals=vitals))
            if i < len(DURATIONS_S):    # a second page later in the session sets its duration
                events.append(view_event(sid, ts=t0 + i + DURATIONS_S[i], vitals={}))
            else:                       # one page only: duration 0
                events.append(event("action", sid, events[-1]["view_id"], ts=t0 + i))
        status, data = self.ingest(self.pa, events)
        self.assertEqual(self.codes(data), {"VALID": len(events)})

    def test_p75_p95_of_web_vitals(self):
        status, data = self.api(self.a, self.pa, "vitals", range="24h")
        self.assertEqual(status, 200, data)
        v = data["vitals"]
        self.assertEqual(v["lcp"]["count"], 10)
        self.assertAlmostEqual(v["lcp"]["p75"], 3750)
        self.assertAlmostEqual(v["lcp"]["p95"], 6740)
        self.assertEqual(v["cls"]["count"], 6)
        self.assertAlmostEqual(v["cls"]["p75"], 0.2125)
        self.assertAlmostEqual(v["cls"]["p95"], 0.2875)
        self.assertEqual(v["inp"]["count"], 7)
        self.assertAlmostEqual(v["inp"]["p75"], 425)
        self.assertAlmostEqual(v["inp"]["p95"], 710)
        self.assertAlmostEqual(v["fcp"]["p75"], 1875)

    def test_p75_p95_of_session_duration(self):
        _, data = self.api(self.a, self.pa, "vitals", range="24h")
        d = data["vitals"]["session_duration_ms"]
        # 10 sessions: 10, 20, 30, 40 s and six of 0 s -> sorted 0 x6, 10000, 20000, 30000, 40000
        # p75: 6.75 -> 10000 + 0.75 x 10000 = 17500 ; p95: 8.55 -> 30000 + 0.55 x 10000 = 35500
        self.assertEqual(data["sessions"], 10)
        self.assertAlmostEqual(d["p75"], 17500, places=3)
        self.assertAlmostEqual(d["p95"], 35500, places=3)

    def test_rejected_events_do_not_skew_the_math(self):
        bad = [view_event(new_id("s_"), vitals={"lcp": -5}), view_event(new_id("s_"), vitals={"cls": 50}),
               view_event(new_id("s_"), vitals={"lcp": 999999}, ts=time.time() + 3 * 86400)]
        self.assertEqual(self.codes(self.ingest(self.pa, bad)[1]), {"ERR_SCHEMA": 2, "ERR_CLOCK_SKEW": 1})
        _, data = self.api(self.a, self.pa, "vitals", range="24h")
        self.assertAlmostEqual(data["vitals"]["lcp"]["p95"], 6740)

    def test_other_tenant_data_never_counts(self):
        self.ingest(self.pb, [view_event(new_id("s_"), vitals={"lcp": 60000})], origin="https://banque-b.example.ma")
        _, data = self.api(self.a, self.pa, "vitals", range="24h")
        self.assertEqual(data["vitals"]["lcp"]["count"], 10)
        _, b = self.api(self.b, self.pb, "vitals", range="24h")
        self.assertEqual(b["vitals"]["lcp"]["p75"], 60000)
