"""Website journeys: validation, variables, step timing on a fake page, and a real browser run
when Playwright and a Chromium are installed."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from monitor import config, journey  # noqa: E402
from monitor.store import Store  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASIC = {"url": "https://a.ma", "steps": [{"action": "click", "text": "Entrer"}]}


class Validation(unittest.TestCase):
    def test_example_is_valid(self):
        j = journey.load(os.path.join(ROOT, "journeys", "exemple-connexion.json"))
        self.assertEqual(j["name"], "Connexion et solde")

    def test_errors(self):
        bad = [{"steps": [{"action": "wait"}]}, {"url": "https://a.ma", "steps": []},
               {"url": "https://a.ma", "steps": [{"action": "dance"}]},
               {"url": "https://a.ma", "steps": [{"action": "click"}]},
               {"url": "https://a.ma", "steps": [{"action": "fill", "label": "E-mail"}]},
               {"url": "https://a.ma", "steps": [{"action": "press"}]},
               {"url": "https://a.ma", "steps": [{"action": "goto"}]}]
        for j in bad:
            with self.subTest(j=j), self.assertRaises(journey.JourneyError):
                journey.validate(j)

    def test_variables_come_from_the_environment(self):
        self.assertEqual(journey.expand("${JOURNEY_EMAIL}!", {"JOURNEY_EMAIL": "a@b.ma"}), "a@b.ma!")
        with self.assertRaises(journey.JourneyError):
            journey.expand("${MISSING}", {})

    def test_journey_monitor_in_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, "journeys", "exemple-connexion.json"), os.path.join(tmp, "j.json"))
            path = os.path.join(tmp, "monitors.json")
            with open(path, "w") as f:
                f.write('{"monitors": [{"id": "login", "type": "journey", "journey": "j.json"}]}')
            m = config.load(path)["monitors"][0]
            self.assertEqual((m["name"], m["interval_minutes"]), ("Connexion et solde", 15))
            self.assertEqual(m["url"], "https://banque.example.ma/connexion")
        with self.assertRaises(config.ConfigError):
            config.parse({"monitors": [{"id": "x", "type": "journey", "journey": "nope.json"}]})


class FakePage:
    """Records the calls a journey makes; fails on the text given in `broken`."""
    def __init__(self, broken=None):
        self.calls, self.broken = [], broken
        self.keyboard = mock.Mock()

    def goto(self, url, **kw):
        self.calls.append(("goto", url))

    def _locator(self, kind, value, **kw):
        page = self
        loc = mock.Mock()

        def act(name):
            def f(*args, **kwargs):
                if value == page.broken:
                    raise type("TimeoutError", (Exception,), {})("Timeout 15000ms exceeded")
                page.calls.append((name, kind, value) + args)
            return f
        for name in ("click", "fill", "select_option", "wait_for"):
            setattr(loc, name, act(name))
        holder = mock.Mock()
        holder.first = loc
        return holder

    def get_by_text(self, t):
        return self._locator("text", t)

    def get_by_label(self, t):
        return self._locator("label", t)

    def get_by_role(self, role, name):
        return self._locator(role, name)

    def get_by_placeholder(self, t):
        return self._locator("placeholder", t)

    def locator(self, s):
        return self._locator("selector", s)

    def wait_for_timeout(self, ms):
        self.calls.append(("wait", ms))

    def screenshot(self, path, **kw):
        self.calls.append(("screenshot", path))


class Script(unittest.TestCase):
    def test_validation(self):
        with self.assertRaises(journey.JourneyError):
            journey.validate({"url": "https://a.ma", "steps": [{"action": "script", "code": "  "}]})
        with self.assertRaises(journey.JourneyError):
            journey.validate({"url": "https://a.ma", "steps": [{"action": "script", "code": "x" * 20001}]})

    def test_source_keeps_the_code_and_the_limit(self):
        src = journey.script_source("return 1;", 3000)
        self.assertTrue(src.startswith("async () => {"))
        self.assertIn("return 1;", src)
        self.assertIn("3000", src)

    def test_thrown_message_becomes_the_error(self):
        page = FakePage()
        page.evaluate = mock.Mock(side_effect=Exception("Error: AssertionFailed: panier vide\n    at eval"))
        r = journey.play(page, {"url": "https://a.ma", "steps": [{"action": "script", "code": "x"}]})
        self.assertEqual(r["error"], "échec à l'étape « étape 1 (script) » : panier vide")


class Play(unittest.TestCase):
    J = journey.validate({"url": "https://a.ma", "steps": [
        {"name": "E-mail", "action": "fill", "label": "E-mail", "value": "${JOURNEY_EMAIL}"},
        {"action": "click", "role": "button", "text": "Se connecter"},
        {"action": "expect", "text": "Solde"}]})

    def test_success_times_every_step(self):
        page = FakePage()
        ticks = iter(x / 10 for x in range(100))
        r = journey.play(page, self.J, env={"JOURNEY_EMAIL": "a@b.ma"}, clock=lambda: next(ticks))
        self.assertTrue(r["ok"], r)
        self.assertEqual([s["name"] for s in r["steps"]],
                         ["Ouvrir la page", "E-mail", "étape 2 (click Se connecter)", "étape 3 (expect Solde)"])
        self.assertTrue(all(s["ms"] == 100 for s in r["steps"]))
        self.assertIn(("fill", "label", "E-mail", "a@b.ma"), page.calls)
        self.assertIn(("click", "button", "Se connecter"), page.calls)

    def test_failure_names_the_step_and_takes_a_screenshot(self):
        page = FakePage(broken="Solde")
        r = journey.play(page, self.J, env={"JOURNEY_EMAIL": "a@b.ma"}, screenshot="/tmp/x.png")
        self.assertFalse(r["ok"])
        self.assertIn("étape 3 (expect Solde)", r["error"])
        self.assertIn("délai dépassé", r["error"])
        self.assertEqual(r["screenshot"], "/tmp/x.png")
        self.assertEqual(r["steps"][-1]["ok"], False)

    def test_missing_variable_fails_cleanly(self):
        r = journey.play(FakePage(), self.J, env={})
        self.assertFalse(r["ok"])
        self.assertIn("JOURNEY_EMAIL", r["error"])

    def test_steps_are_kept_in_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(os.path.join(tmp, "m.db"))
            store.add_check("j", {"ok": True, "ms": 900, "steps": [{"name": "Ouvrir", "ms": 400, "ok": True}]}, 1)
            self.assertIn("Ouvrir", store.last_checks("j", 1)[0]["steps"])
            store.close()


def browser():
    try:
        import playwright  # noqa: F401
    except ImportError:
        return None
    return os.environ.get("JOURNEY_BROWSER") or shutil.which("google-chrome") or shutil.which("chromium")


PAGE = """<!doctype html><html lang="fr"><body>
<form onsubmit="event.preventDefault(); setTimeout(() => {
  document.body.innerHTML = document.getElementById('email').value === 'a@b.ma'
    ? '<h1>Solde disponible : 1 200 MAD</h1>' : '<p>Identifiants invalides</p>'; }, 200)">
<label for="email">E-mail</label><input id="email">
<label for="pw">Mot de passe</label><input id="pw" type="password">
<button>Se connecter</button></form></body></html>""".encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


@unittest.skipUnless(browser(), "Playwright or a Chromium is not installed")
class RealBrowser(unittest.TestCase):
    def test_login_journey(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        j = journey.validate({"url": url, "device": "Pixel 7", "steps": [
            {"action": "fill", "label": "E-mail", "value": "${JOURNEY_EMAIL}"},
            {"action": "fill", "label": "Mot de passe", "value": "secret"},
            {"action": "click", "role": "button", "text": "Se connecter"},
            {"action": "expect", "text": "Solde disponible", "timeout_ms": 5000}]})
        try:
            with mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
                ok = journey.run(j, env={"JOURNEY_EMAIL": "a@b.ma"}, executable=browser())
                self.assertTrue(ok["ok"], ok)
                self.assertEqual(len(ok["steps"]), 5)
                with tempfile.TemporaryDirectory() as tmp:
                    shot = os.path.join(tmp, "fail.png")
                    ko = journey.run(j, env={"JOURNEY_EMAIL": "x@b.ma"}, executable=browser(), screenshot=shot)
                    self.assertFalse(ko["ok"])
                    self.assertIn("Solde disponible", ko["error"])
                    self.assertTrue(os.path.getsize(shot) > 1000)
        finally:
            server.shutdown()
            server.server_close()

    def test_script_steps_check_the_dom_and_show_each_screen(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        j = journey.validate({"url": url, "device": "iPhone 15", "steps": [
            {"name": "Formulaire", "action": "script", "code": "assert($$('input').length === 2, 'deux champs'); return $$('input').length;"},
            {"name": "Connexion", "action": "script", "code": "await fill('#email', 'a@b.ma'); await click('button'); await waitFor(() => text('h1').includes('Solde'));"},
            {"name": "Montant", "action": "script", "code": "const n = parseInt(text('h1').replace(/\\D/g, ''), 10); assert(n > 5000, `solde trop bas : ${n}`);"}]})
        try:
            with mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
                r = journey.run(j, executable=browser(), shots=True)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(r["ok"])
        self.assertEqual(r["steps"][1]["value"], "2")
        self.assertTrue(r["steps"][2]["ok"])
        self.assertIn("solde trop bas : 1200", r["error"])
        self.assertTrue(all(s["shot"] for s in r["steps"]))
        self.assertEqual((r["device"], r["viewport"]["width"]), ("iPhone 15", 393))


if __name__ == "__main__":
    unittest.main()
