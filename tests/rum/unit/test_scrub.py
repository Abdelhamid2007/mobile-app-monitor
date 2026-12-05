"""Personal data never reaches the Data Health samples."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from webapp.rum import scrub  # noqa: E402


class Scrub(unittest.TestCase):
    def check(self, raw, secret, mark):
        out = scrub.scrub(raw)
        self.assertNotIn(secret, out, out)
        self.assertIn(mark, out, out)

    def test_each_pattern_is_masked(self):
        self.check("contact: salma.idrissi@exemple.ma", "salma.idrissi@exemple.ma", "[email]")
        self.check("tel +212 6 61 23 45 67", "61 23 45 67", "[phone]")
        self.check("tel 00212661234567", "661234567", "[phone]")
        self.check("tel 0661234567", "0661234567", "[phone]")
        self.check("tel 07.61.23.45.67", "07.61.23.45.67", "[phone]")
        self.check("fr +33 6 12 34 56 78", "12 34 56 78", "[phone]")
        self.check("from 196.200.131.7", "196.200.131.7", "[ip]")
        self.check("from 2001:db8:85a3::8a2e:370:7334", "8a2e:370:7334", "[ip]")
        self.check("from fe80:0:0:0:202:b3ff:fe1e:8329", "fe1e:8329", "[ip]")
        self.check("pan 4111 1111 1111 1111", "4111 1111", "[card]")
        self.check("pan 5555555555554444", "5555555555554444", "[card]")
        self.check("auth eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlX19f", "eyJzdWIi", "[jwt]")
        self.check("Authorization: Bearer abc.def-123456789", "abc.def-123456789", "Bearer [token]")

    def test_secret_query_parameters(self):
        out = scrub.scrub("https://shop.ma/cb?id=42&token=s3cr3t&password=hunter2&email=a%40b.ma&api_key=K&lang=fr")
        for secret in ("s3cr3t", "hunter2", "a%40b.ma", "=K&"):
            self.assertNotIn(secret, out)
        self.assertIn("id=42", out)
        self.assertIn("lang=fr", out)

    def test_ordinary_values_are_kept(self):
        raw = '{"ts":1733440000000,"lcp":2500.5,"cls":0.12,"type":"view","url":"https://shop.ma/produits/42"}'
        self.assertEqual(scrub.scrub(raw), raw)
        self.assertEqual(scrub.scrub("order 1234567890123456"), "order 1234567890123456")   # fails the Luhn check

    def test_preview_is_bounded_and_scrubbed(self):
        p = scrub.preview({"email": "x@y.ma", "blob": "z" * 5000})
        self.assertLessEqual(len(p), scrub.PREVIEW_MAX)
        self.assertNotIn("x@y.ma", p)
        self.assertTrue(p.endswith("…"))
        self.assertEqual(scrub.preview({"a": 1}), '{"a":1}')
        self.assertLessEqual(len(scrub.preview("q" * 10000, limit=40)), 40)
        self.assertEqual(scrub.scrub(None), "")


if __name__ == "__main__":
    unittest.main()
