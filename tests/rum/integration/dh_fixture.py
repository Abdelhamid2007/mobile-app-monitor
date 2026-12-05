"""A Data Health test bed: a temporary database, two clients each with a logged-in admin and a RUM project."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from webapp import auth  # noqa: E402
from webapp.server import App  # noqa: E402

PASSWORD = "correct-horse-1"


class Browser:
    def __init__(self, app, ip):
        self.app, self.ip, self.cookie, self.csrf = app, ip, "", ""

    def call(self, method, path, body=None, headers=None, raw=None):
        path, _, query = path.partition("?")
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "REMOTE_ADDR": self.ip,
                   "CONTENT_LENGTH": str(len(data)), "wsgi.input": io.BytesIO(data), "HTTP_COOKIE": self.cookie}
        if self.csrf:
            environ["HTTP_X_CSRF_TOKEN"] = self.csrf
        environ.update(headers or {})
        out = {}

        def start(status, hdrs):
            out["status"], out["headers"] = int(status.split()[0]), hdrs
        result = b"".join(self.app(environ, start))
        for k, v in out["headers"]:
            if k == "Set-Cookie":
                self.cookie = v.split(";")[0]
        return out["status"], (json.loads(result) if result else None)

    def login(self, email):
        status, data = self.call("POST", "/api/login", {"email": email, "password": PASSWORD})
        assert status == 200, data
        self.csrf = data["csrf"]
        return self


def event(kind="view", session="s-1", view="v-1", ts=None, **extra):
    e = {"event_id": uuid.uuid4().hex, "session_id": session, "view_id": view, "type": kind,
         "timestamp": (time.time() if ts is None else ts) * 1000, "url": "https://shop-a.ma/produits",
         "sdk_version": "1.0.0"}
    e.update(extra)
    return {k: v for k, v in e.items() if v is not None}


class DataHealthCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = App(os.path.join(self.tmp.name, "app.db"), env={}, secure_cookies=False)
        self.app.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                        ("owner@test.ma", "Owner", "owner", auth.hash_password(PASSWORD), time.time()))
        self.owner = Browser(self.app, "10.0.0.1").login("owner@test.ma")
        for name, email in (("Boutique A", "admin@a.ma"), ("Boutique B", "admin@b.ma")):
            status, data = self.owner.call("POST", "/api/admin/orgs", {"name": name, "plan": "pro", "admin_email": email,
                                                                       "admin_password": PASSWORD})
            assert status == 201, data
        self.org_a = self.app.db.one("SELECT org_id FROM users WHERE email='admin@a.ma'")["org_id"]
        self.a = Browser(self.app, "10.0.0.2").login("admin@a.ma")
        self.b = Browser(self.app, "10.0.0.3").login("admin@b.ma")
        self.pa = self.project(self.a, "shop-a.ma")
        self.pb = self.project(self.b, "shop-b.ma")

    def tearDown(self):
        self.app.db.conn().close()
        self.tmp.cleanup()

    def project(self, client, domain):
        status, data = client.call("POST", "/api/projects", {"name": f"Site {domain}", "allowed_domains": [domain]})
        assert status == 201, data
        return data

    def ingest(self, project, events, origin=None, body=None):
        domain = project["allowed_domains"][0]
        return Browser(self.app, "10.1.0.1").call(
            "POST", f"/rum/v1/collect?key={project['api_key']}", body if body is not None else {"events": events},
            headers={"HTTP_ORIGIN": origin or f"https://{domain}", "CONTENT_TYPE": "application/json"})

    def health(self, client, project, what, **query):
        q = "&".join(f"{k}={v}" for k, v in query.items())
        return client.call("GET", f"/api/projects/{project['id']}/data-health/{what}" + (f"?{q}" if q else ""))
