"""Website journeys replayed with no model: a list of steps (open, tap, type, check) played in a
real browser with Playwright, timed step by step.

A journey is a JSON file, written by hand or by an assistant from a sentence in plain French
("se connecter, ouvrir le solde, vérifier qu'il s'affiche"):

{
  "name": "Connexion et solde",
  "url": "https://banque.example.ma/login",
  "device": "Pixel 7",
  "steps": [
    {"name": "Saisir l'e-mail", "action": "fill", "label": "E-mail", "value": "${JOURNEY_EMAIL}"},
    {"name": "Saisir le mot de passe", "action": "fill", "label": "Mot de passe", "value": "${JOURNEY_PASSWORD}"},
    {"name": "Se connecter", "action": "click", "role": "button", "text": "Se connecter"},
    {"name": "Voir le solde", "action": "expect", "text": "Solde disponible"}
  ]
}

Actions: goto (url), click (text, role + text, label or selector), fill (label, placeholder or
selector + value), press (key), select (label or selector + value), expect (text or selector,
optional "absent": true), wait (ms), script (code). Each step may set "timeout_ms" (default 15000).
"${NAME}" in a value or url is read from the environment: passwords never go in the file.

A script step runs JavaScript in the page, as an async function, with these helpers:
  $(sel) / $$(sel)            first element / list of elements matching a CSS selector
  text(sel)                   trimmed text of an element ("" when absent)
  assert(condition, message)  fails the step with the message when the condition is false
  waitFor(sel or fn, ms)      waits for an element, or for a function to return a truthy value
  click(sel), fill(sel, v)    clicks an element / types a value (input and change events)
  sleep(ms)
The step fails when the script throws or returns false; any other value it returns is kept.

Playwright is optional: pip install playwright && python3 -m playwright install chromium.
"""
import json
import os
import re
import time

ACTIONS = {"goto", "click", "fill", "press", "select", "expect", "wait", "script"}
MAX_SCRIPT = 20000
VAR = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")
DEFAULT_TIMEOUT_MS = 15000


class JourneyError(ValueError):
    pass


def load(path):
    with open(path, encoding="utf-8") as f:
        return validate(json.load(f))


def validate(journey):
    if not str(journey.get("url", "")).startswith(("http://", "https://")):
        raise JourneyError("a journey needs a \"url\" starting with http:// or https://")
    steps = journey.get("steps")
    if not isinstance(steps, list) or not steps:
        raise JourneyError("a journey needs a non-empty \"steps\" list")
    for i, step in enumerate(steps, 1):
        action = step.get("action")
        if action not in ACTIONS:
            raise JourneyError(f"step {i}: unknown action {action!r}")
        if action == "goto" and not step.get("url"):
            raise JourneyError(f"step {i}: goto needs a url")
        if action in ("click", "expect") and not any(step.get(k) for k in ("text", "label", "selector")):
            raise JourneyError(f"step {i}: {action} needs text, label or selector")
        if action in ("fill", "select") and ("value" not in step or not any(
                step.get(k) for k in ("label", "placeholder", "selector"))):
            raise JourneyError(f"step {i}: {action} needs a value and a label, placeholder or selector")
        if action == "press" and not step.get("key"):
            raise JourneyError(f"step {i}: press needs a key")
        if action == "script" and not (isinstance(step.get("code"), str) and step["code"].strip()):
            raise JourneyError(f"step {i}: script needs JavaScript code")
        if action == "script" and len(step["code"]) > MAX_SCRIPT:
            raise JourneyError(f"step {i}: script longer than {MAX_SCRIPT} characters")
    journey.setdefault("name", journey["url"])
    return journey


def expand(value, env=None):
    """Replaces ${NAME} with the environment variable NAME; a missing one is an error."""
    env = os.environ if env is None else env

    def sub(match):
        if match.group(1) not in env:
            raise JourneyError(f"environment variable {match.group(1)} is not set")
        return env[match.group(1)]
    return VAR.sub(sub, str(value))


SCRIPT_HELPERS = r"""
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const text = (s) => { const e = document.querySelector(s); return e ? (e.innerText || e.textContent || "").trim() : ""; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
class AssertionFailed extends Error {}
const assert = (c, m) => { if (!c) throw new AssertionFailed(m || "assertion fausse"); };
const waitFor = async (what, ms = __TIMEOUT__) => {
  const end = Date.now() + ms;
  for (;;) {
    const v = typeof what === "function" ? await what() : document.querySelector(what);
    if (v) return v;
    if (Date.now() > end) throw new AssertionFailed("attente dépassée : " + (typeof what === "function" ? "condition" : what));
    await sleep(100);
  }
};
const click = async (s) => { const e = await waitFor(s); e.click(); return e; };
const fill = async (s, v) => {
  const e = await waitFor(s);
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), "value");
  setter && setter.set ? setter.set.call(e, v) : (e.value = v);
  e.dispatchEvent(new Event("input", { bubbles: true }));
  e.dispatchEvent(new Event("change", { bubbles: true }));
  return e;
};
"""


def script_source(code, timeout_ms):
    """The function Playwright evaluates: helpers, the user's code, a time limit. Sent as source
    over the DevTools protocol, so the site's Content-Security-Policy does not block it."""
    helpers = SCRIPT_HELPERS.replace("__TIMEOUT__", str(int(timeout_ms)))
    return ("async () => {\n" + helpers +
            "const __run = async () => {\n" + code + "\n};\n"
            "const __limit = new Promise((_, no) => setTimeout(() => no(new Error(\"délai dépassé (" +
            str(int(timeout_ms)) + " ms)\")), " + str(int(timeout_ms)) + "));\n"
            "const __v = await Promise.race([__run(), __limit]);\n"
            "if (__v === false) throw new Error(\"le script a renvoyé false\");\n"
            "if (__v === undefined || __v === null || __v === true) return null;\n"
            "try { return JSON.stringify(__v).slice(0, 500); } catch (e) { return String(__v).slice(0, 500); }\n}")


def describe(step, i):
    if step.get("name"):
        return step["name"]
    if step["action"] == "script":
        return f"étape {i} (script)"
    target = step.get("text") or step.get("label") or step.get("placeholder") or step.get("selector") or step.get("url") or ""
    return f"étape {i} ({step['action']} {target})".strip()


def locate(page, step):
    if step.get("selector"):
        return page.locator(step["selector"]).first
    if step.get("label"):
        return page.get_by_label(step["label"]).first
    if step.get("placeholder"):
        return page.get_by_placeholder(step["placeholder"]).first
    if step.get("role"):
        return page.get_by_role(step["role"], name=step["text"]).first
    return page.get_by_text(step["text"]).first


def do_step(page, step, env=None):
    timeout = float(step.get("timeout_ms", DEFAULT_TIMEOUT_MS))
    action = step["action"]
    if action == "goto":
        page.goto(expand(step["url"], env), timeout=timeout, wait_until="load")
    elif action == "click":
        locate(page, step).click(timeout=timeout)
    elif action == "fill":
        locate(page, step).fill(expand(step["value"], env), timeout=timeout)
    elif action == "select":
        locate(page, step).select_option(expand(step["value"], env), timeout=timeout)
    elif action == "press":
        page.keyboard.press(step["key"])
    elif action == "wait":
        page.wait_for_timeout(float(step.get("ms", 1000)))
    elif action == "expect":
        locate(page, step).wait_for(state="hidden" if step.get("absent") else "visible", timeout=timeout)
    elif action == "script":
        return page.evaluate(script_source(step["code"], timeout))


def snap(page):
    """A small JPEG of the screen, base64, for the step by step view (None when it fails)."""
    import base64
    try:
        return base64.b64encode(page.screenshot(type="jpeg", quality=60, scale="css")).decode()
    except Exception:
        return None


def script_error(e):
    """The message a script threw, without Playwright's stack."""
    msg = str(e).strip()
    for prefix in ("Error: ", "AssertionFailed: "):
        if prefix in msg:
            msg = msg.split(prefix, 1)[1]
    return msg.splitlines()[0][:300] if msg else type(e).__name__


def play(page, journey, env=None, screenshot=None, clock=time.monotonic, shots=False):
    """Plays the journey on an open Playwright page. Returns {"ok", "ms", "error", "steps"},
    with the time of each step; on a failure, a screenshot of the page when screenshot is a path.
    With shots, each step also carries "shot": the screen after it, as base64 JPEG."""
    result = {"ok": False, "ms": None, "error": "", "steps": []}
    start = clock()
    steps = [{"action": "goto", "url": journey["url"], "name": "Ouvrir la page"}] + list(journey["steps"])
    for i, step in enumerate(steps):
        name = describe(step, i)
        t0, value = clock(), None
        try:
            value = do_step(page, step, env)
        except JourneyError as e:
            result["error"] = f"{name} : {e}"
        except Exception as e:   # Playwright raises its own TimeoutError and Error types
            if step["action"] == "script":
                kind = script_error(e)
            else:
                first = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                kind = "délai dépassé" if "Timeout" in type(e).__name__ else first[:200]
            result["error"] = f"échec à l'étape « {name} » : {kind}"
        ms = round((clock() - t0) * 1000)
        entry = {"name": name, "ms": ms, "ok": not result["error"]}
        if value is not None:
            entry["value"] = value
        if shots:
            entry["shot"] = snap(page)
        result["steps"].append(entry)
        if result["error"]:
            if screenshot:
                try:
                    page.screenshot(path=screenshot, full_page=False)
                    result["screenshot"] = screenshot
                except Exception:
                    pass
            break
    else:
        result["ok"] = True
    result["ms"] = round((clock() - start) * 1000)
    return result


def run(journey, env=None, screenshot=None, executable=None, shots=False):
    """Opens a fresh browser (phone size when journey["device"] names a Playwright device),
    plays the journey and closes everything. Never shares cookies between two runs."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "ms": None, "steps": [],
                "error": "Playwright n'est pas installé (pip install playwright && python3 -m playwright install chromium)"}
    executable = executable or os.environ.get("JOURNEY_BROWSER") or None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=executable)
        try:
            options = dict(p.devices[journey["device"]]) if journey.get("device") else {}
            options.pop("default_browser_type", None)
            context = browser.new_context(locale=journey.get("locale", "fr-MA"), bypass_csp=True, **options)
            page = context.new_page()
            result = play(page, journey, env, screenshot, shots=shots)
            result["device"] = journey.get("device") or "Desktop Chrome"
            result["viewport"] = options.get("viewport") or {"width": 1280, "height": 720}
            return result
        finally:
            browser.close()
