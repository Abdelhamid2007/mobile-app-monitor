"""End to end with a real browser: a sample shop page loads the RUM SDK from the app, the visitor loads the page,
clicks, triggers a fetch and a JavaScript error, and all four arrive in the query API with the right session,
view and trace_id. Also checks that logout() and switchUser() rotate session_id and clear user_id at once.

Needs Python Playwright and Chromium (pip install playwright && python -m playwright install chromium).
JOURNEY_BROWSER may point at another Chromium binary, as for monitor/journey.py."""
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from rum.helpers import RumCase, serve

try:
    from playwright.sync_api import sync_playwright
except ImportError:            # the e2e suite is optional where Playwright is missing
    sync_playwright = None

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 15


class Shop(BaseHTTPRequestHandler):
    """The customer's site: serves sample.html and a small API whose request headers we keep."""
    page = b""
    seen = []                  # headers of every /api/ping call

    def do_GET(self):
        if self.path.startswith("/api/ping"):
            Shop.seen.append({k.lower(): v for k, v in self.headers.items()})
            body, ctype = b'{"ok": true}', "application/json"
        else:
            body, ctype = Shop.page, "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@unittest.skipIf(sync_playwright is None, "Python Playwright n'est pas installé")
class SdkEndToEndTest(RumCase):
    def setUp(self):
        super().setUp()
        self.base, stop = serve(self.app)
        self.addCleanup(stop)
        shop = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
        threading.Thread(target=shop.serve_forever, daemon=True).start()
        self.addCleanup(shop.shutdown)
        self.shop = f"http://127.0.0.1:{shop.server_port}"
        self.project = self.make_project(self.a, "Boutique e2e", ["127.0.0.1"])
        with open(os.path.join(HERE, "sample.html"), encoding="utf-8") as f:
            html = f.read()
        Shop.page = (html.replace("__SDK__", f"{self.base}/rum/v1/rum.js")
                     .replace("__KEY__", self.project["api_key"])
                     .replace("__ENDPOINT__", self.base)).encode()
        Shop.seen = []
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch(headless=True, executable_path=os.environ.get("JOURNEY_BROWSER") or None)
        self.addCleanup(self.browser.close)
        self.page = self.browser.new_page()
        self.console = []
        self.page.on("console", lambda m: self.console.append(f"{m.type}: {m.text}"))

    # Helpers --------------------------------------------------------------------------------------
    def events(self):
        _, data = self.api(self.a, self.project, "events", limit=500)
        return data.get("events", []) if isinstance(data, dict) else []

    def wait_for(self, predicate, what):
        deadline, evs = time.time() + TIMEOUT, []
        while time.time() < deadline:
            evs = self.events()
            if predicate(evs):
                return evs
            time.sleep(0.25)
        self.fail(f"{what} n'est pas arrivé en {TIMEOUT} s. Reçu : {json.dumps(evs)[:2000]}\n"
                  f"Console : {self.console[-20:]}")

    def sdk_flush(self):
        self.page.evaluate("() => window.MAMRum && MAMRum.flush && MAMRum.flush()")

    @staticmethod
    def of(evs, type_):
        return [e for e in evs if e["type"] == type_]

    # Tests ----------------------------------------------------------------------------------------
    def test_page_load_click_fetch_and_error_arrive(self):
        self.page.goto(self.shop + "/")
        self.page.click("#buy")
        self.page.wait_for_function("document.getElementById('result').textContent === 'payé'")
        self.page.click("#boom")
        self.page.wait_for_timeout(200)
        self.sdk_flush()

        def complete(evs):
            types = {e["type"] for e in evs}
            return {"view", "action", "resource", "error"} <= types
        evs = self.wait_for(complete, "Le chargement, le clic, le fetch et l'erreur")

        sessions = {e["session_id"] for e in evs}
        self.assertEqual(len(sessions), 1, "un seul visiteur, une seule session")
        views = {e.get("view_id") for e in evs}
        self.assertEqual(len(views), 1, "une seule page vue")
        self.assertEqual({e.get("release") for e in evs}, {"e2e-1.0"})
        self.assertEqual(len({e["event_id"] for e in evs}), len(evs), "event_id uniques")

        view = self.of(evs, "view")[0]
        self.assertIn("/", view.get("url") or view["data"].get("url", ""))
        clicks = [e for e in self.of(evs, "action") if "buy" in json.dumps(e) or "Payer" in json.dumps(e)]
        self.assertTrue(clicks, self.of(evs, "action"))
        errors = self.of(evs, "error")
        self.assertIn("Boom e2e: panier vide", json.dumps(errors, ensure_ascii=False))

        # Trace linking: the shop's backend received a traceparent whose trace id is the resource event's trace_id
        pings = [e for e in self.of(evs, "resource") if "/api/ping" in json.dumps(e)]
        self.assertEqual(len(pings), 1, self.of(evs, "resource"))
        self.assertEqual(len(Shop.seen), 1)
        traceparent = Shop.seen[0].get("traceparent", "")
        parts = traceparent.split("-")
        self.assertEqual(len(parts), 4, f"traceparent W3C attendu, reçu {traceparent!r}")
        self.assertEqual(parts[0], "00")
        self.assertRegex(parts[1], r"^[0-9a-f]{32}$")
        self.assertNotEqual(parts[1], "0" * 32)
        self.assertEqual(pings[0]["trace_id"], parts[1])

        # Readable through the session view too, with the page's Web Vitals
        _, data = self.api(self.a, self.project, f"sessions/{sessions.pop()}")
        self.assertEqual(len(data["views"]), 1)
        self.assertIsNotNone(data["views"][0].get("ttfb"))

    def test_logout_rotates_session_and_clears_user(self):
        self.page.goto(self.shop + "/")
        self.page.evaluate("() => MAMRum.setUser('client-1')")
        self.page.click("#buy")
        self.page.wait_for_function("document.getElementById('result').textContent === 'payé'")
        self.page.evaluate("() => MAMRum.logout()")
        self.page.click("#boom")                       # first event after logout
        self.page.wait_for_timeout(200)
        self.sdk_flush()
        evs = self.wait_for(lambda e: self.of(e, "error"), "L'erreur après la déconnexion")
        after = self.of(evs, "error")[0]
        before = [e for e in evs if e["session_id"] != after["session_id"]]
        new_session = [e for e in evs if e["session_id"] == after["session_id"]]
        self.assertTrue(any(e["type"] == "action" for e in before), "le clic avant la déconnexion")
        self.assertEqual({e.get("user_id") for e in before if e["type"] != "view"}, {"client-1"})
        self.assertEqual({e.get("user_id") for e in new_session}, {None}, "user_id effacé tout de suite")
        self.assertGreaterEqual(len(new_session), 2, "le clic et l'erreur après la déconnexion")

    def test_switch_user_rotates_session_at_once(self):
        self.page.goto(self.shop + "/")
        self.page.evaluate("() => MAMRum.setUser('client-1')")
        self.page.click("#buy")
        self.page.wait_for_function("document.getElementById('result').textContent === 'payé'")
        self.page.evaluate("() => MAMRum.switchUser('client-2')")
        self.page.click("#boom")
        self.page.wait_for_timeout(200)
        self.sdk_flush()
        evs = self.wait_for(lambda e: self.of(e, "error"), "L'erreur après le changement de compte")
        first = {e["session_id"] for e in evs if e.get("user_id") == "client-1"}
        second = {e["session_id"] for e in evs if e.get("user_id") == "client-2"}
        self.assertTrue(first and second)
        self.assertFalse(first & second, "les deux comptes ne partagent aucune session")
        self.assertEqual(self.of(evs, "error")[0]["user_id"], "client-2")
