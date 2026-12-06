"""p75 / p95 against hand-computed synthetic datasets (linear interpolation between closest ranks)."""
import random
import statistics
import unittest

from webapp.rum import stats


class PercentileTest(unittest.TestCase):
    def check(self, values, p75, p95):
        self.assertAlmostEqual(stats.percentile(values, 75), p75, places=9)
        self.assertAlmostEqual(stats.percentile(values, 95), p95, places=9)

    def test_lcp_ten_page_loads(self):
        # sorted: 1200 1500 1800 2100 2500 2600 3000 4000 5200 8000
        # p75: rank 9 x 0.75 = 6.75 -> 3000 + 0.75 x 1000 = 3750
        # p95: rank 8.55 -> 5200 + 0.55 x 2800 = 6740
        self.check([2500, 1200, 8000, 1800, 3000, 2100, 5200, 1500, 4000, 2600], 3750, 6740)

    def test_cls_six_views(self):
        # p75: 5 x 0.75 = 3.75 -> 0.1 + 0.75 x 0.15 = 0.2125 ; p95: 4.75 -> 0.25 + 0.75 x 0.05 = 0.2875
        self.check([0.3, 0, 0.05, 0.25, 0.01, 0.1], 0.2125, 0.2875)

    def test_inp_odd_size(self):
        # p75: 6 x 0.75 = 4.5 -> 350 + 0.5 x 150 = 425 ; p95: 5.7 -> 500 + 0.7 x 300 = 710
        self.check([50, 80, 120, 200, 350, 500, 800], 425, 710)

    def test_session_durations_even_size(self):
        # 10 s, 20 s, 30 s, 40 s in ms: p75 2.25 -> 32500 ; p95 2.85 -> 38500
        self.check([40000, 10000, 30000, 20000], 32500, 38500)

    def test_ties(self):
        self.check([100, 100, 100, 200], 125, 185)
        self.check([7, 7, 7, 7], 7, 7)

    def test_one_value_empty_and_none(self):
        self.check([42], 42, 42)
        self.assertIsNone(stats.percentile([], 75))
        self.assertIsNone(stats.percentile([None, None], 95))
        self.check([None, 1, None, 2, 3, 4, 5], 4, 4.8)

    def test_bounds(self):
        xs = [3, 1, 2]
        self.assertEqual(stats.percentile(xs, 0), 1)
        self.assertEqual(stats.percentile(xs, 100), 3)
        self.assertEqual(stats.percentile(xs, 50), 2)

    def test_matches_statistics_inclusive_on_random_sets(self):
        rng = random.Random(2026)
        for n in (2, 3, 10, 101, 1000):
            xs = [rng.lognormvariate(7.5, 0.6) for _ in range(n)]
            q = statistics.quantiles(xs, n=100, method="inclusive")
            with self.subTest(n=n):
                self.assertAlmostEqual(stats.percentile(xs, 75), q[74], places=6)
                self.assertAlmostEqual(stats.percentile(xs, 95), q[94], places=6)

    def test_summary(self):
        s = stats.summary([50, 80, 120, 200, 350, 500, 800, None])
        self.assertEqual(s["count"], 7)
        self.assertEqual(s["p50"], 200)
        self.assertEqual(s["p75"], 425)
        self.assertAlmostEqual(s["p95"], 710)
        self.assertEqual(stats.summary([]), {"count": 0, "p50": None, "p75": None, "p95": None})


if __name__ == "__main__":
    unittest.main()
