"""Every stateless validation rule (schema, domain, clock skew), its edges to the second, and the rule order."""
import unittest

from rum.helpers import NOW, event, view_event
from webapp.rum import validate as v

DAY = 86400
ALLOWED = ["shop.example.ma", "*.cdn.example.ma"]
ORIGIN = "https://shop.example.ma"


def classify(ev, origin=ORIGIN, now=NOW):
    return v.classify(ev, ALLOWED, origin, now)


class SchemaTest(unittest.TestCase):
    def ev(self, **kw):
        return event("action", ts=NOW) | kw

    def test_a_good_event_of_each_type_is_valid(self):
        for t in v.TYPES:
            with self.subTest(type=t):
                self.assertEqual(classify(event(t, view_id="v_1", ts=NOW)), v.VALID)

    def test_each_required_field_missing_or_empty(self):
        for field in ("session_id", "timestamp", "type", "event_id"):
            for bad in ("missing", "", None):
                with self.subTest(field=field, value=bad):
                    ev = self.ev()
                    if bad == "missing":
                        del ev[field]
                    else:
                        ev[field] = bad
                    self.assertEqual(classify(ev), v.ERR_SCHEMA)

    def test_malformed_values(self):
        for bad in ({"type": "telepathy"}, {"timestamp": "2026-05-28"}, {"timestamp": -5}, {"timestamp": True},
                    {"timestamp": float("nan")}, {"session_id": 42}, {"session_id": "a b"}, {"session_id": "x" * 129},
                    {"event_id": "<script>"}, {"view_id": "../../etc"}, {"trace_id": "XYZ"},
                    {"trace_id": "0af7651916cd43dd8448eb211c80319"}, {"user_id": 7}, {"duration": -1}):
            with self.subTest(bad=bad):
                self.assertEqual(classify(self.ev(**bad)), v.ERR_SCHEMA)

    def test_trace_id_32_hex_is_fine(self):
        self.assertEqual(classify(self.ev(trace_id="0af7651916cd43dd8448eb211c80319c")), v.VALID)

    def test_negative_web_vitals(self):
        for k in ("lcp", "fcp", "inp", "ttfb", "fid", "cls"):
            with self.subTest(vital=k):
                self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={k: -0.001})), v.ERR_SCHEMA)
                self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={k: 0})), v.VALID)

    def test_non_numeric_vitals(self):
        for bad in ("1200", True, float("inf"), float("nan"), [1]):
            with self.subTest(value=bad):
                self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={"lcp": bad})), v.ERR_SCHEMA)
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals="fast")), v.ERR_SCHEMA)

    def test_missing_vitals_are_fine(self):
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={"lcp": None})), v.VALID)
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={})), v.VALID)

    def test_cls_limit_is_ten_inclusive(self):
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={"cls": 10})), v.VALID)
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={"cls": 10.01})), v.ERR_SCHEMA)
        self.assertEqual(classify(view_event("s_1", ts=NOW, vitals={"cls": 10.000001})), v.ERR_SCHEMA)

    def test_not_a_dict(self):
        for bad in ([], "event", 3, None):
            with self.subTest(bad=bad):
                self.assertEqual(classify(bad), v.ERR_SCHEMA)


class DomainTest(unittest.TestCase):
    def test_exact_and_wildcard(self):
        cases = {"shop.example.ma": True, "SHOP.Example.MA": True, "www.shop.example.ma": False,
                 "example.ma": False, "img.cdn.example.ma": True, "a.b.cdn.example.ma": True,
                 "cdn.example.ma": False, "evilcdn.example.ma": False, "shop.example.ma.evil.com": False, "": False}
        for host, ok in cases.items():
            with self.subTest(host=host):
                self.assertEqual(v.domain_ok(v.host_of(f"https://{host}:8443") if host else "", ALLOWED), ok)

    def test_origin_header_wins_over_page_url(self):
        ev = event("action", ts=NOW, url="https://shop.example.ma/")
        self.assertEqual(classify(ev, origin="https://evil.example.com"), v.ERR_DOMAIN)
        self.assertEqual(classify(ev, origin=""), v.VALID)             # server-side sender: the page URL decides
        self.assertEqual(classify(ev | {"url": "https://evil.example.com/"}, origin=""), v.ERR_DOMAIN)

    def test_no_allowed_domain_refuses_all(self):
        self.assertEqual(v.classify(event("action", ts=NOW), [], ORIGIN, NOW), v.ERR_DOMAIN)

    def test_garbage_origin(self):
        for origin in ("null", "https://[::1", "javascript:alert(1)"):
            with self.subTest(origin=origin):
                self.assertEqual(classify(event("action", ts=NOW), origin=origin), v.ERR_DOMAIN)


class ClockSkewTest(unittest.TestCase):
    def at(self, seconds_from_now):
        ev = event("action")
        ev["timestamp"] = (NOW + seconds_from_now) * 1000
        return classify(ev)

    def test_edges_to_the_second(self):
        self.assertEqual(self.at(DAY), v.VALID)
        self.assertEqual(self.at(DAY + 1), v.ERR_CLOCK_SKEW)
        self.assertEqual(self.at(DAY + 0.001), v.ERR_CLOCK_SKEW)
        self.assertEqual(self.at(-7 * DAY), v.VALID)
        self.assertEqual(self.at(-7 * DAY - 1), v.ERR_CLOCK_SKEW)
        self.assertEqual(self.at(0), v.VALID)

    def test_seconds_instead_of_milliseconds_is_skew(self):
        ev = event("action")
        ev["timestamp"] = NOW          # an SDK bug: seconds, read as 1970
        self.assertEqual(classify(ev), v.ERR_CLOCK_SKEW)


class RuleOrderTest(unittest.TestCase):
    """Domain, then schema, then clock skew: the first failing rule is the code."""

    def test_domain_before_schema(self):
        ev = event("action", ts=NOW)
        del ev["session_id"]
        self.assertEqual(classify(ev, origin="https://evil.example.com"), v.ERR_DOMAIN)

    def test_schema_before_clock_skew(self):
        ev = event("action", ts=NOW + 30 * DAY)
        del ev["type"]
        self.assertEqual(classify(ev), v.ERR_SCHEMA)

    def test_codes_are_the_documented_ones(self):
        self.assertEqual(set(v.CODES), {"VALID", "ERR_SCHEMA", "ERR_DOMAIN", "ERR_CLOCK_SKEW", "ERR_RATE_LIMIT",
                                        "ERR_DUPLICATE"})


if __name__ == "__main__":
    unittest.main()
