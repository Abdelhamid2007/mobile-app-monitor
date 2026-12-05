"""Data Health counters and samples: grouping, flush math, the 20-sample ring buffer, the 24 h TTL."""
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from webapp import db as dbm  # noqa: E402
from webapp.rum import health  # noqa: E402

T0 = 1_765_000_000.0 - (1_765_000_000.0 % 60)   # the start of a minute


def ev(i=0, **extra):
    e = {"event_id": f"e{i}", "session_id": "s1", "type": "view", "timestamp": T0 * 1000,
         "sdk_version": "1.0.0", "url": "https://shop.ma/p"}
    e.update(extra)
    return e


class HealthBufferTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = dbm.DB(os.path.join(self.tmp.name, "t.db"))
        with self.db.tx() as c:
            c.executescript(health.SCHEMA)
        self.buf = health.HealthBuffer(self.db)

    def tearDown(self):
        self.db.conn().close()
        self.tmp.cleanup()

    def counts(self):
        return {(r["project_id"], r["bucket_minute"], r["sdk_version"], r["status"], r["error_code"]): r["count"]
                for r in self.db.all("SELECT * FROM rum_health_minute")}

    def test_grouping_and_flush_math(self):
        for i in range(5):
            self.buf.observe(1, ev(i), "VALID", now=T0 + 1)
        self.buf.observe(1, ev(9), "ERR_SCHEMA", now=T0 + 59)
        self.buf.observe(1, ev(10, sdk_version="2.0.0"), "VALID", now=T0 + 30)
        self.buf.observe(1, ev(11), "VALID", now=T0 + 60)            # next minute
        self.buf.observe(2, ev(12), "ERR_DOMAIN", now=T0 + 2)        # other project
        self.assertEqual(self.db.all("SELECT * FROM rum_health_minute"), [])   # nothing written before a flush
        self.assertEqual(self.buf.flush(now=T0 + 61), 9)
        self.assertEqual(self.counts(), {
            (1, T0, "1.0.0", "accepted", ""): 5, (1, T0, "1.0.0", "dropped", "ERR_SCHEMA"): 1,
            (1, T0, "2.0.0", "accepted", ""): 1, (1, T0 + 60, "1.0.0", "accepted", ""): 1,
            (2, T0, "1.0.0", "dropped", "ERR_DOMAIN"): 1})
        # a second flush adds to the same rows
        for i in range(3):
            self.buf.observe(1, ev(20 + i), "VALID", now=T0 + 5)
        self.buf.flush(now=T0 + 62)
        self.assertEqual(self.counts()[(1, T0, "1.0.0", "accepted", "")], 8)
        self.assertEqual(self.buf.flush(now=T0 + 63), 0)

    def test_sdk_version_and_url_from_nested_fields(self):
        self.buf.observe(1, {"sdk": {"version": "3.1"}, "view": {"url": "https://a.ma/?email=x@y.ma"}}, "ERR_SCHEMA", now=T0)
        self.buf.observe(1, "not even an object", "ERR_SCHEMA", now=T0)
        self.buf.flush(now=T0)
        rows = self.db.all("SELECT sdk_version, page_url, preview FROM rum_health_samples ORDER BY id")
        self.assertEqual(rows[0]["sdk_version"], "3.1")
        self.assertNotIn("x@y.ma", rows[0]["page_url"])
        self.assertNotIn("x@y.ma", rows[0]["preview"])
        self.assertEqual(rows[1], {"sdk_version": "", "page_url": "", "preview": "not even an object"})

    def test_ring_buffer_keeps_newest_20(self):
        for i in range(15):
            self.buf.observe(1, ev(i), "ERR_SCHEMA", now=T0 + i)
        self.buf.flush(now=T0 + 20)
        for i in range(15, 40):
            self.buf.observe(1, ev(i), "ERR_DUPLICATE", now=T0 + i)
        self.buf.observe(2, ev(99), "ERR_DOMAIN", now=T0)
        self.buf.flush(now=T0 + 41)
        kept = self.db.all("SELECT preview FROM rum_health_samples WHERE project_id=1 ORDER BY id")
        self.assertEqual(len(kept), 20)
        self.assertEqual([f'"e{i}"' in k["preview"] for i, k in zip(range(20, 40), kept)], [True] * 20)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM rum_health_samples WHERE project_id=2")["n"], 1)
        # valid events are counted but never sampled
        self.buf.observe(1, ev(100), "VALID", now=T0 + 42)
        self.buf.flush(now=T0 + 42)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM rum_health_samples WHERE project_id=1")["n"], 20)

    def test_samples_expire_after_24h(self):
        self.buf.observe(1, ev(1), "ERR_SCHEMA", now=T0)
        self.buf.observe(1, ev(2), "ERR_SCHEMA", now=T0 + 3600)
        self.buf.flush(now=T0 + 3600)
        self.buf.flush(now=T0 + 86400 + 1)   # an empty flush still purges
        rows = self.db.all("SELECT preview, expires FROM rum_health_samples")
        self.assertEqual(len(rows), 1)
        self.assertIn('"e2"', rows[0]["preview"])
        self.assertEqual(rows[0]["expires"], T0 + 3600 + 86400)

    def test_failed_flush_keeps_the_data(self):
        self.buf.observe(1, ev(1), "VALID", now=T0)
        self.buf.observe(1, ev(2), "ERR_SCHEMA", now=T0)
        with self.db.tx() as c:
            c.execute("ALTER TABLE rum_health_minute RENAME TO hidden")
        with self.assertRaises(Exception):
            self.buf.flush(now=T0)
        with self.db.tx() as c:
            c.execute("ALTER TABLE hidden RENAME TO rum_health_minute")
        self.assertEqual(self.buf.flush(now=T0), 2)
        self.assertEqual(sum(self.counts().values()), 2)

    def test_concurrent_observers_lose_nothing(self):
        def send(k):
            for i in range(500):
                self.buf.observe(k % 3, ev(i), "VALID" if i % 5 else "ERR_SCHEMA", now=T0 + i % 120)
        threads = [threading.Thread(target=send, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for _ in range(5):
            self.buf.flush(now=T0)
        for t in threads:
            t.join()
        self.buf.flush(now=T0)
        self.assertEqual(sum(self.counts().values()), 4000)
        dropped = sum(n for k, n in self.counts().items() if k[3] == "dropped")
        self.assertEqual(dropped, 800)

    def test_full_buffer_wakes_the_flush_thread(self):
        buf = health.HealthBuffer(self.db, flush_every=3600, flush_at=10).start()
        try:
            for i in range(10):
                buf.observe(1, ev(i), "VALID")
            for _ in range(100):
                if self.db.one("SELECT SUM(count) AS n FROM rum_health_minute")["n"] == 10:
                    break
                threading.Event().wait(0.05)
            self.assertEqual(self.db.one("SELECT SUM(count) AS n FROM rum_health_minute")["n"], 10)
            buf.observe(1, ev(11), "VALID")
        finally:
            buf.stop()   # flushes what is left
        self.assertEqual(self.db.one("SELECT SUM(count) AS n FROM rum_health_minute")["n"], 11)


if __name__ == "__main__":
    unittest.main()
