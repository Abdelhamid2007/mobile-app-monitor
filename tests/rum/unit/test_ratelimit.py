"""Token bucket per project with a fake clock, and the bounded set of recent event ids."""
import threading
import unittest

from rum.helpers import FixedClock
from webapp.rum.dedup import RecentIds
from webapp.rum.ratelimit import RateLimiter


class RateLimiterTest(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock(1000)
        self.rl = RateLimiter(clock=self.clock)

    def test_burst_then_refill(self):
        self.assertEqual(self.rl.take(1, 15, 60, 10), 10)       # the burst
        self.assertEqual(self.rl.take(1, 1, 60, 10), 0)
        self.clock.advance(2.5)                                 # 60/min = 1 token/s
        self.assertEqual(self.rl.take(1, 5, 60, 10), 2)
        self.clock.advance(0.5)                                 # 0.5 left + 0.5 = 1
        self.assertEqual(self.rl.take(1, 5, 60, 10), 1)
        self.clock.advance(3600)                                # refill never passes the burst
        self.assertEqual(self.rl.take(1, 100, 60, 10), 10)

    def test_steady_rate_over_a_minute(self):
        self.rl.take(1, 10, 600, 10)
        got = 0
        for _ in range(60):
            self.clock.advance(1)
            got += self.rl.take(1, 100, 600, 10)
        self.assertEqual(got, 600)

    def test_projects_are_independent(self):
        self.assertEqual(self.rl.take(1, 50, 60, 10), 10)
        self.assertEqual(self.rl.take(2, 5, 60, 10), 5)
        self.assertEqual(self.rl.take(1, 1, 60, 10), 0)
        self.assertEqual(self.rl.take(2, 5, 60, 10), 5)

    def test_reset(self):
        self.rl.take(1, 10, 60, 10)
        self.rl.reset(1)
        self.assertEqual(self.rl.take(1, 10, 60, 10), 10)

    def test_threads_never_overspend(self):
        got, lock = [], threading.Lock()

        def hit():
            for _ in range(50):
                n = self.rl.take(7, 3, 60, 100)
                with lock:
                    got.append(n)
        threads = [threading.Thread(target=hit) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(got), 100)


class RecentIdsTest(unittest.TestCase):
    def test_new_then_seen(self):
        r = RecentIds()
        self.assertTrue(r.add(1, "e1"))
        self.assertFalse(r.add(1, "e1"))
        self.assertTrue(r.add(2, "e1"))         # another project: not a duplicate

    def test_bounded_and_oldest_forgotten(self):
        r = RecentIds(size=3)
        for e in ("a", "b", "c"):
            r.add(1, e)
        self.assertFalse(r.add(1, "a"))         # refreshes "a"
        r.add(1, "d")                           # evicts "b", the oldest
        self.assertEqual(len(r.seen), 3)
        self.assertTrue(r.add(1, "b"))
        self.assertFalse(r.add(1, "a"))

    def test_concurrent_adds_accept_each_id_once(self):
        r, wins, lock = RecentIds(), [], threading.Lock()

        def go():
            for i in range(200):
                if r.add(1, f"e{i}"):
                    with lock:
                        wins.append(i)
        threads = [threading.Thread(target=go) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(wins), list(range(200)))


if __name__ == "__main__":
    unittest.main()
