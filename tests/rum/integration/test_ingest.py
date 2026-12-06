"""Ingestion end to end: every event is classified, valid ones land as session, view and events and are readable
through the query API, and each ERR_* rule fires from the real collect endpoint."""
import json
import time

from rum.helpers import ORIGIN_A, RumCase, event, new_id, session_events, view_event

HOUR, DAY = 3600, 86400


class IngestTest(RumCase):
    def test_valid_session_lands_and_is_readable(self):
        sid = new_id("s_")
        events = session_events(sid)
        status, data = self.ingest(self.pa, events)
        self.assertEqual(status, 202, data)
        self.assertEqual(self.codes(data), {"VALID": 4})

        status, data = self.api(self.a, self.pa, f"sessions/{sid}")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["session"]["session_id"], sid)
        self.assertEqual(data["session"]["user_id"], "client-42")
        self.assertEqual(data["session"]["release"], "2.3.1")
        self.assertEqual(sorted(e["event_id"] for e in data["events"]), sorted(e["event_id"] for e in events))
        self.assertEqual(len(data["views"]), 1)
        self.assertEqual(data["views"][0]["view_id"], events[0]["view_id"])
        self.assertEqual(data["views"][0]["lcp"], 1800)

        status, data = self.api(self.a, self.pa, "errors")
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["errors"]), 1)
        self.assertEqual(data["errors"][0]["message"], "TypeError: x is undefined")
        self.assertEqual(data["errors"][0]["count"], 1)
        self.assertEqual(data["errors"][0]["last"]["event_id"], events[3]["event_id"])

    def test_payload_is_stored_unchanged(self):
        ev = event("action", name="click #payer", target="button.cta")
        self.assertEqual(self.ingest(self.pa, [ev])[0], 202)
        _, data = self.api(self.a, self.pa, "events", session_id=ev["session_id"])
        stored = [e for e in data["events"] if e["event_id"] == ev["event_id"]]
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["type"], "action")
        self.assertAlmostEqual(stored[0]["ts"], ev["timestamp"] / 1000, places=3)
        self.assertEqual(stored[0]["data"]["name"], "click #payer")
        self.assertEqual(stored[0]["data"]["target"], "button.cta")

    # One test per rule, through the endpoint ------------------------------------------------------
    def assertRejected(self, ev, code, origin=None):
        status, data = self.ingest(self.pa, [ev], origin=origin)
        self.assertEqual(status, 202, data)
        self.assertEqual(self.codes(data), {code: 1}, ev)
        self.assertEqual(data["results"], [code])
        self.assertEqual(data["accepted"], 0)
        _, rows = self.api(self.a, self.pa, "events", session_id=ev.get("session_id") or "none")
        self.assertEqual([e for e in rows.get("events", []) if e["event_id"] == ev.get("event_id")], [],
                         f"{code}: un événement rejeté ne doit pas être stocké")

    def test_missing_required_fields(self):
        for field in ("session_id", "timestamp", "type", "event_id"):
            with self.subTest(field=field):
                ev = event("action")
                del ev[field]
                self.assertRejected(ev, "ERR_SCHEMA")

    def test_bad_values(self):
        for vitals in ({"lcp": -1}, {"fcp": -0.5}, {"inp": -10}, {"ttfb": -1}, {"cls": -0.01}, {"cls": 10.01}):
            with self.subTest(vitals=vitals):
                self.assertRejected(view_event(new_id("s_"), vitals=vitals), "ERR_SCHEMA")
        for bad in ({"type": "telepathy"}, {"timestamp": "hier"}, {"session_id": ""}):
            with self.subTest(bad=bad):
                self.assertRejected(event("action") | bad, "ERR_SCHEMA")

    def test_cls_ten_is_the_limit(self):
        status, data = self.ingest(self.pa, [view_event(new_id("s_"), vitals={"cls": 10})])
        self.assertEqual(self.codes(data), {"VALID": 1})

    def test_origin_not_allowed(self):
        for origin in ("https://evil.example.com", "https://shop.example.ma.evil.com", "http://localhost:3000"):
            with self.subTest(origin=origin):
                self.assertRejected(event("action"), "ERR_DOMAIN", origin=origin)

    def test_clock_skew_edges(self):
        now = time.time()
        for ts, code in ((now + DAY - 60, "VALID"), (now + DAY + 60, "ERR_CLOCK_SKEW"),
                         (now - 7 * DAY + 60, "VALID"), (now - 7 * DAY - 60, "ERR_CLOCK_SKEW")):
            with self.subTest(offset_h=round((ts - now) / HOUR, 2)):
                status, data = self.ingest(self.pa, [event("action", ts=ts)])
                self.assertEqual(self.codes(data), {code: 1})

    def test_duplicate_event_id_is_stored_once(self):
        ev = event("action")
        self.assertEqual(self.codes(self.ingest(self.pa, [ev])[1]), {"VALID": 1})
        self.assertEqual(self.codes(self.ingest(self.pa, [ev])[1]), {"ERR_DUPLICATE": 1})
        twice = event("action")
        self.assertEqual(self.codes(self.ingest(self.pa, [twice, dict(twice)])[1]), {"VALID": 1, "ERR_DUPLICATE": 1})
        _, rows = self.api(self.a, self.pa, "events", session_id=ev["session_id"])
        self.assertEqual([e["event_id"] for e in rows["events"]], [ev["event_id"]])

    def test_same_event_id_in_two_projects_is_not_a_duplicate(self):
        ev = event("action")
        self.assertEqual(self.codes(self.ingest(self.pa, [ev])[1]), {"VALID": 1})
        self.assertEqual(self.codes(self.ingest(self.pb, [ev])[1]), {"VALID": 1})

    def test_mixed_batch_keeps_valid_events(self):
        good = event("action")
        bad = event("action")
        del bad["session_id"]
        status, data = self.ingest(self.pa, [good, bad, event("error", ts=time.time() + 3 * DAY)])
        self.assertEqual(self.codes(data), {"VALID": 1, "ERR_SCHEMA": 1, "ERR_CLOCK_SKEW": 1})

    # Transport ------------------------------------------------------------------------------------
    def test_unknown_key_is_refused(self):
        status, _ = self.ingest(self.pa, [event("action")], key="rum_nope")
        self.assertEqual(status, 401)

    def test_sendbeacon_text_plain(self):
        status, data = self.ingest(self.pa, [event("action")], content_type="text/plain;charset=UTF-8")
        self.assertEqual(status, 202, data)
        self.assertEqual(self.codes(data), {"VALID": 1})

    def test_cors_preflight_only_for_allowed_origins(self):
        path = f"{self.COLLECT}?key={self.pa['api_key']}"
        status, _, headers = self.public.call("OPTIONS", path, headers={"Origin": ORIGIN_A,
                                                                         "Access-Control-Request-Method": "POST"})
        self.assertIn(status, (200, 204))
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), ORIGIN_A)
        status, _, headers = self.public.call("OPTIONS", path, headers={"Origin": "https://evil.example.com",
                                                                         "Access-Control-Request-Method": "POST"})
        self.assertNotEqual(headers.get("Access-Control-Allow-Origin"), "https://evil.example.com")
        self.assertNotEqual(headers.get("Access-Control-Allow-Origin"), "*")

    def test_invalid_json_and_oversized_batch(self):
        status, _, _ = self.public.call("POST", f"{self.COLLECT}?key={self.pa['api_key']}", raw=b"{nope",
                                        headers={"Origin": ORIGIN_A})
        self.assertEqual(status, 400)
        big = json.dumps({"events": [event("action", blob="x" * 1000) for _ in range(300)]}).encode()
        status, _, _ = self.public.call("POST", f"{self.COLLECT}?key={self.pa['api_key']}", raw=big,
                                        headers={"Origin": ORIGIN_A})
        self.assertEqual(status, 413)
