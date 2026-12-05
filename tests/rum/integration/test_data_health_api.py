"""The three Data Health endpoints match the events sent, for 24 h and 7 days, and stay within the project."""
import time
import unittest

from .dh_fixture import Browser, DataHealthCase, event
from webapp.rum import integrity


class DataHealthApi(DataHealthCase):
    def send_mix(self):
        """6 valid, then 1 schema, 2 domain, 1 clock-skew and 1 duplicate rejection."""
        view = event("view", user_id="u-1", release="2.3.0")
        good = [view] + [event(k, user_id="u-1", release="2.3.0", trace_id="0af7651916cd43dd8448eb211c80319c")
                         for k in ("action", "resource", "error")] + [event("action"), event("resource", session="ghost", view="v-9")]
        status, data = self.ingest(self.pa, good)
        self.assertEqual((status, data["accepted"]), (202, 6), data)
        bad = [event("view", session=None), event("view", url="https://evil.ma/x"),
               event("action", ts=time.time() + 2 * 86400), dict(view)]
        status, data = self.ingest(self.pa, bad)
        self.assertEqual(data["results"], ["ERR_SCHEMA", "VALID", "ERR_CLOCK_SKEW", "ERR_DUPLICATE"], data)
        # the Origin header wins over the url: sending from another origin is a domain error
        status, data = self.ingest(self.pa, [event("view"), event("view")], origin="https://other.ma")
        self.assertEqual(data["results"], ["ERR_DOMAIN", "ERR_DOMAIN"])
        return 7, 5

    def test_summary_counts_and_reasons(self):
        accepted, dropped = self.send_mix()
        integrity.run_all(self.app.db)
        for rng in ("24h", "7d"):
            status, s = self.health(self.a, self.pa, "summary", range=rng)
            self.assertEqual(status, 200, s)
            self.assertEqual((s["range"], s["accepted"], s["dropped"], s["total"]), (rng, accepted, dropped, 12))
            reasons = {r["code"]: (r["count"], r["share"]) for r in s["drop_reasons"]}
            self.assertEqual(reasons, {"ERR_DOMAIN": (2, 40.0), "ERR_SCHEMA": (1, 20.0), "ERR_CLOCK_SKEW": (1, 20.0),
                                       "ERR_DUPLICATE": (1, 20.0)})
            self.assertTrue(all(r["meaning"] for r in s["drop_reasons"]))
            self.assertEqual(s["sdk_versions"], [{"sdk_version": "1.0.0", "accepted": 7, "dropped": 5}])
            # 6 child events (action, resource, error, action, resource of a ghost session, action of the 2nd batch):
            # the ghost session's resource is the only orphan
            self.assertEqual((s["child_events"], s["orphan_events"]), (5, 1))
            self.assertEqual(s["orphan_rate"], 20.0)
            # 7 valid events: 4 with user_id and release (view + 3 children), 3 with trace_id
            self.assertEqual(s["completeness_events"], 7)
            self.assertEqual(s["completeness"], {"user_id": round(400 / 7, 2), "release": round(400 / 7, 2),
                                                 "trace_id": round(300 / 7, 2)})
            self.assertEqual(s["health_score"], round(100 * 7 / 12 * 0.8, 2))
            self.assertIsNotNone(s["integrity_at"])

    def test_empty_project(self):
        status, s = self.health(self.a, self.pa, "summary")
        self.assertEqual(status, 200)
        self.assertEqual((s["range"], s["accepted"], s["dropped"], s["health_score"], s["orphan_rate"]), ("24h", 0, 0, None, None))
        self.assertEqual(s["drop_reasons"], [])

    def test_timeseries_buckets(self):
        self.send_mix()
        for rng, step, n in (("24h", 900, 96), ("7d", 3600, 168)):
            status, t = self.health(self.a, self.pa, "timeseries", range=rng)
            self.assertEqual(status, 200, t)
            self.assertEqual((t["step"], len(t["points"])), (step, n))
            ts = [p["ts"] for p in t["points"]]
            self.assertEqual(ts, sorted(ts))
            self.assertTrue(all(b - a == step for a, b in zip(ts, ts[1:])))
            self.assertTrue(ts[-1] <= time.time() < ts[-1] + step)
            self.assertEqual((sum(p["accepted"] for p in t["points"]), sum(p["dropped"] for p in t["points"])), (7, 5))

    def test_old_counts_leave_the_24h_range(self):
        old = int((time.time() - 3 * 86400) // 60) * 60
        self.app.db.run("INSERT INTO rum_health_minute VALUES (?,?,?,?,?,?)", (self.pa["id"], old, "0.9", "dropped", "ERR_SCHEMA", 4))
        self.assertEqual(self.health(self.a, self.pa, "summary", range="24h")[1]["dropped"], 0)
        self.assertEqual(self.health(self.a, self.pa, "summary", range="7d")[1]["dropped"], 4)
        self.assertEqual(sum(p["dropped"] for p in self.health(self.a, self.pa, "timeseries", range="7d")[1]["points"]), 4)

    def test_samples_newest_first_scrubbed_and_capped(self):
        for i in range(25):
            self.ingest(self.pa, [event("view", session=None, user_email=f"client{i}@gmail.com", phone="+212 661234567",
                                        url=f"https://shop-a.ma/p/{i}?token=s3cretTok{i}")])
        status, data = self.health(self.a, self.pa, "samples")
        self.assertEqual(status, 200)
        samples = data["samples"]
        self.assertEqual(len(samples), 20)
        self.assertEqual(samples[0]["page_url"], "https://shop-a.ma/p/24?token=[redacted]")
        self.assertEqual(samples[-1]["page_url"], "https://shop-a.ma/p/5?token=[redacted]")
        for s in samples:
            self.assertEqual((s["error_code"], s["sdk_version"]), ("ERR_SCHEMA", "1.0.0"))
            self.assertNotIn("@gmail.com", s["preview"])
            self.assertNotIn("661234567", s["preview"])
            self.assertNotIn("s3cretTok", s["preview"])
            self.assertLessEqual(len(s["preview"]), 512)

    def test_unreadable_batch_is_a_sample(self):
        status, _ = Browser(self.app, "10.1.0.1").call(
            "POST", f"/rum/v1/collect?key={self.pa['api_key']}", raw=b"{not json",
            headers={"HTTP_ORIGIN": "https://shop-a.ma", "CONTENT_TYPE": "application/json"})
        self.assertEqual(status, 400)
        s = self.health(self.a, self.pa, "summary")[1]
        self.assertEqual((s["dropped"], s["drop_reasons"][0]["code"]), (1, "ERR_SCHEMA"))
        self.assertEqual(len(self.health(self.a, self.pa, "samples")[1]["samples"]), 1)

    def test_bad_range_is_400(self):
        for what in ("summary", "timeseries"):
            for bad in ("30d", "24H", "1", "7d;drop"):
                self.assertEqual(self.health(self.a, self.pa, what, range=bad)[0], 400, (what, bad))

    def test_project_isolation(self):
        self.send_mix()
        self.ingest(self.pb, [event("view", url="https://shop-b.ma/")])
        sb = self.health(self.b, self.pb, "summary")[1]
        self.assertEqual((sb["accepted"], sb["dropped"]), (1, 0))
        self.assertEqual(self.health(self.b, self.pb, "samples")[1]["samples"], [])
        for what in ("summary", "timeseries", "samples"):
            self.assertEqual(self.health(self.b, self.pa, what)[0], 404, what)    # another client's project
            self.assertEqual(self.health(self.a, {"id": 999999}, what)[0], 404, what)
            self.assertEqual(Browser(self.app, "10.0.0.9").call("GET", f"/api/projects/{self.pa['id']}/data-health/{what}")[0], 401)
        # the platform team reads a client's project only with that client chosen
        self.assertEqual(self.owner.call("GET", f"/api/projects/{self.pa['id']}/data-health/summary")[0], 400)
        status, s = self.owner.call("GET", f"/api/projects/{self.pa['id']}/data-health/summary?org={self.org_a}")
        self.assertEqual((status, s["accepted"]), (200, 7))


if __name__ == "__main__":
    unittest.main()
