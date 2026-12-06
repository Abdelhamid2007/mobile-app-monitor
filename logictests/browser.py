"""Screens for the report: a page opened as a test customer (with its cookies), and the checkout
journey played with the payment provider's domains blocked. Playwright is optional: without it,
the tests run the same and the report simply has no screens."""
import base64
import fnmatch
import os

from monitor import journey as journeys


def available():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


class Browser:
    def __init__(self, executable=None, device=None):
        self.executable = executable or os.environ.get("JOURNEY_BROWSER") or None
        self.device = device

    def _open(self, p, device=None):
        browser = p.chromium.launch(headless=True, executable_path=self.executable)
        options = dict(p.devices[device]) if device and device in p.devices else {}
        options.pop("default_browser_type", None)
        return browser, browser.new_context(locale="fr-MA", **options)

    def capture(self, url, cookies=()):
        """The page as this customer sees it, a JPEG in base64 (None when it fails)."""
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser, context = self._open(p, self.device)
                try:
                    if cookies:
                        context.add_cookies(list(cookies))
                    page = context.new_page()
                    page.goto(url, timeout=20000, wait_until="load")
                    return base64.b64encode(page.screenshot(type="jpeg", quality=60)).decode()
                finally:
                    browser.close()
        except Exception:
            return None

    def play(self, journey, block=(), env=None):
        """Plays a journey while every request to the blocked domains fails (patterns like
        "*.stripe.com", "cmi.co.ma"), keeping a screen after each step."""
        try:
            journey = journeys.validate(dict(journey))
            from playwright.sync_api import sync_playwright
        except (journeys.JourneyError, ImportError) as e:
            return {"ok": False, "error": f"parcours impossible : {e}", "steps": []}
        patterns = [b.strip().lower() for b in block if b.strip()]

        def blocked(url):
            host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0].lower()
            return any(host == pat or fnmatch.fnmatch(host, pat) or host.endswith("." + pat) for pat in patterns)
        try:
            with sync_playwright() as p:
                browser, context = self._open(p, journey.get("device"))
                try:
                    context.route("**/*", lambda route: route.abort("connectionrefused") if blocked(route.request.url)
                                  else route.continue_())
                    page = context.new_page()
                    return journeys.play(page, journey, env, shots=True)
                finally:
                    browser.close()
        except Exception as e:
            return {"ok": False, "error": f"navigateur indisponible : {str(e)[:200]}", "steps": []}
