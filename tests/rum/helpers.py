"""Shared fixtures for the RUM test suite.

Every test gets its own temporary SQLite file (never data/app.db), two client organisations with one RUM
project each, a logged-in browser per organisation, and builders for events and batches.

    from rum.helpers import RumCase, event, view_event, batch

The suite runs from the repository root with `python3 -m unittest discover -s tests -t tests`
or through `npm run test:<suite>` (scripts/run_tests.py), which also points WEBAPP_DB at a throwaway folder.
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import uuid
from socketserver import ThreadingMixIn
from urllib.parse import urlencode
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from webapp import auth  # noqa: E402
from webapp.server import App  # noqa: E402

PASSWORD = "correct-horse-1"
DATA_DIR = os.path.realpath(os.path.join(ROOT, "data"))
NOW = 1_780_000_000.0          # a fixed "now" (2026-05-28) for pure tests
SDK = "1.0.0-test"


def assert_isolated(path):
    """Refuse to run against the real data folder: tests only ever touch temporary files."""
    real = os.path.realpath(path)
    if real == DATA_DIR or real.startswith(DATA_DIR + os.sep):
        raise RuntimeError(f"Refus : un test pointe vers les données réelles ({path}).")
    return path


class FixedClock:
    """A clock tests move by hand: clock() returns now, clock.advance(s) moves it."""

    def __init__(self, now=NOW):
        self.now = float(now)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds
        return self.now


# Builders -----------------------------------------------------------------------------------------

def new_id(prefix=""):
    return prefix + uuid.uuid4().hex


def event(type_="action", session_id=None, view_id=None, ts=None, **extra):
    """One RUM event as the SDK sends it. ts is in milliseconds, like Date.now()."""
    ev = {"event_id": new_id("e_"), "type": type_, "session_id": session_id or new_id("s_"),
          "timestamp": int((ts if ts is not None else time.time()) * 1000), "sdk_version": SDK,
          "url": "https://shop.example.ma/panier"}
    if view_id is not None:
        ev["view_id"] = view_id
    ev.update(extra)
    return ev


def view_event(session_id, view_id=None, ts=None, vitals=None, **extra):
    """A page view with its Web Vitals (lcp/fcp/inp/ttfb in ms, cls unitless)."""
    v = {"lcp": 1800, "fcp": 900, "cls": 0.05, "inp": 120, "ttfb": 300} if vitals is None else vitals
    return event("view", session_id, view_id or new_id("v_"), ts, vitals=v, **extra)


def session_events(session_id=None, ts=None, user_id="client-42", release="2.3.1", trace_id=None):
    """A complete little session: a view, then an action, a resource and an error linked to it."""
    sid = session_id or new_id("s_")
    vid = new_id("v_")
    common = {"user_id": user_id, "release": release}
    return [
        view_event(sid, vid, ts, **common),
        event("action", sid, vid, ts, name="click #payer", **common),
        event("resource", sid, vid, ts, name="GET /api/panier", status=200, duration=84,
              trace_id=trace_id or uuid.uuid4().hex, **common),
        event("error", sid, vid, ts, message="TypeError: x is undefined", **common),
    ]


def batch(events):
    return {"events": list(events)}


# HTTP ---------------------------------------------------------------------------------------------

class Client:
    """A browser talking to the WSGI app in-process: keeps the session cookie, sends the CSRF header."""

    def __init__(self, app, ip="10.0.0.1"):
        self.app, self.ip, self.cookie, self.csrf = app, ip, "", ""

    def call(self, method, path, body=None, headers=None, raw=None, content_type="application/json"):
        path, _, query = path.partition("?")
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "REMOTE_ADDR": self.ip,
                   "CONTENT_LENGTH": str(len(data)), "CONTENT_TYPE": content_type,
                   "wsgi.input": io.BytesIO(data), "HTTP_COOKIE": self.cookie}
        if self.csrf:
            environ["HTTP_X_CSRF_TOKEN"] = self.csrf
        for k, v in (headers or {}).items():
            environ["HTTP_" + k.upper().replace("-", "_")] = v
        out = {}

        def start(status, hdrs):
            out["status"], out["headers"] = int(status.split()[0]), hdrs
        payload = b"".join(self.app(environ, start))
        for k, v in out["headers"]:
            if k == "Set-Cookie":
                self.cookie = v.split(";")[0]
        ctype = dict(out["headers"]).get("Content-Type", "")
        if payload and ctype.startswith("application/json"):
            payload = json.loads(payload)
        return out["status"], payload, dict(out["headers"])

    def get(self, path, **query):
        return self.call("GET", path + ("?" + urlencode(query) if query else ""))

    def login(self, email, password=PASSWORD):
        status, data, _ = self.call("POST", "/api/login", {"email": email, "password": password})
        if status == 200:
            self.csrf = data["csrf"]
        return status, data


class _ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 128     # socketserver's default backlog of 5 resets connections under parallel batches


class _Quiet(WSGIRequestHandler):
    def log_message(self, *a):
        pass


def serve(app):
    """Start the app on a random local port in a thread; returns (base_url, stop)."""
    httpd = make_server("127.0.0.1", 0, app, server_class=_ThreadingWSGIServer, handler_class=_Quiet)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def stop():
        httpd.shutdown()
        httpd.server_close()
    return f"http://127.0.0.1:{httpd.server_port}", stop


# The test case ------------------------------------------------------------------------------------

ORIGIN_A, ORIGIN_B = "https://shop.example.ma", "https://banque-b.example.ma"


class RumCase(unittest.TestCase):
    """A fresh app on a temporary DB, two tenants (A and B) each with one RUM project.

    self.a / self.b       logged-in admins of org A / org B
    self.pa / self.pb     their projects (dicts with id, api_key, allowed_domains...)
    self.ingest(project, events, origin=...) posts a batch to the public collect endpoint
    """
    COLLECT = "/rum/v1/collect"
    PROJECTS = "/api/projects"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rum-test-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = assert_isolated(os.path.join(self.tmp.name, "app.db"))
        self.app = App(self.db_path, env={}, secure_cookies=False)
        self.addCleanup(self.close_app)
        self.app.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                        ("owner@test.ma", "Owner", "owner", auth.hash_password(PASSWORD), time.time()))
        self.owner = Client(self.app, "10.0.0.1")
        self.assertEqual(self.owner.login("owner@test.ma")[0], 200)
        self.org_a = self.make_org("Boutique A", "admin@a.ma")
        self.org_b = self.make_org("Banque B", "admin@b.ma")
        self.a, self.b = Client(self.app, "10.0.0.2"), Client(self.app, "10.0.0.3")
        self.assertEqual(self.a.login("admin@a.ma")[0], 200)
        self.assertEqual(self.b.login("admin@b.ma")[0], 200)
        self.pa = self.make_project(self.a, "Boutique web", [ORIGIN_A.split("//")[1]])
        self.pb = self.make_project(self.b, "Banque en ligne", [ORIGIN_B.split("//")[1]])
        self.public = Client(self.app, "203.0.113.7")   # a visitor's browser: no session

    def close_app(self):
        for name in ("rum_health", "rum_flusher"):
            obj = getattr(self.app, name, None)
            stop = getattr(obj, "stop", None)
            if callable(stop):
                stop()

    def make_org(self, name, email, plan="business"):
        status, data, _ = self.owner.call("POST", "/api/admin/orgs", {"name": name, "plan": plan, "admin_email": email,
                                                                     "admin_password": PASSWORD})
        self.assertEqual(status, 201, data)
        return data

    def make_project(self, client, name, domains, **extra):
        status, data, _ = client.call("POST", self.PROJECTS, {"name": name, "allowed_domains": domains} | extra)
        self.assertEqual(status, 201, data)
        return data

    def ingest(self, project, events, origin=None, key=None, content_type="application/json"):
        """Post a batch as a browser would; returns (status, body)."""
        origin = origin or (ORIGIN_A if project is self.pa else ORIGIN_B)
        raw = json.dumps(batch(events)).encode()
        status, data, _ = self.public.call("POST", f"{self.COLLECT}?key={key or project['api_key']}", raw=raw,
                                           headers={"Origin": origin}, content_type=content_type)
        return status, data

    @staticmethod
    def codes(data):
        """{status_or_error_code: count} from a collect answer, VALID included (adapter for the answer shape)."""
        counts = dict(data.get("counts") or {})
        return {k: v for k, v in counts.items() if v}

    def flush(self):
        """Push buffered health counters and samples to the DB before reading Data Health."""
        buf = getattr(self.app, "rum_health", None)
        if buf is not None:
            buf.flush()

    def api(self, client, project, tail, **query):
        status, data, _ = client.get(f"{self.PROJECTS}/{project['id']}/{tail}", **query)
        return status, data

    def health(self, client, project, tail, **query):
        status, data, _ = client.get(f"/api/projects/{project['id']}/data-health/{tail}", **query)
        return status, data
