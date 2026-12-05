"""The application's tables, next to the monitor's own (checks, incidents) in one SQLite file."""
import json
import re
import sqlite3
import threading
import time
import unicodedata

from .rum.health import SCHEMA as HEALTH_SCHEMA
from .rum.schema import SCHEMA as RUM_SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  plan TEXT NOT NULL DEFAULT 'starter',
  active INTEGER NOT NULL DEFAULT 1,
  failures_before_alert INTEGER NOT NULL DEFAULT 2,
  email_to TEXT NOT NULL DEFAULT '[]',
  whatsapp_to TEXT NOT NULL DEFAULT '[]',
  status_page_public INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  org_id INTEGER REFERENCES orgs(id) ON DELETE CASCADE,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL,
  password TEXT NOT NULL,
  created REAL NOT NULL,
  last_login REAL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL,
  created REAL NOT NULL,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS monitors (
  id INTEGER PRIMARY KEY,
  org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'http',
  url TEXT NOT NULL,
  interval_minutes REAL NOT NULL DEFAULT 5,
  timeout_seconds REAL NOT NULL DEFAULT 15,
  keyword TEXT NOT NULL DEFAULT '',
  expect_low INTEGER NOT NULL DEFAULT 200,
  expect_high INTEGER NOT NULL DEFAULT 399,
  ssl_warn_days INTEGER NOT NULL DEFAULT 14,
  journey TEXT,
  paused INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY,
  ts REAL NOT NULL,
  user_id INTEGER,
  org_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS test_runs (
  id INTEGER PRIMARY KEY,
  org_id INTEGER REFERENCES orgs(id) ON DELETE SET NULL,
  user_id INTEGER,
  ts REAL NOT NULL,
  inputs TEXT NOT NULL,
  run_id INTEGER,
  run_url TEXT,
  schedule_id INTEGER
);
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY,
  org_id INTEGER REFERENCES orgs(id) ON DELETE SET NULL,
  title TEXT NOT NULL DEFAULT '',
  created REAL,
  status TEXT,
  conclusion TEXT,
  url TEXT,
  collected REAL,
  results TEXT
);
CREATE TABLE IF NOT EXISTS schedules (
  id INTEGER PRIMARY KEY,
  org_id INTEGER REFERENCES orgs(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  inputs TEXT NOT NULL,
  cadence TEXT NOT NULL,
  hour INTEGER NOT NULL DEFAULT 6,
  minute INTEGER NOT NULL DEFAULT 0,
  weekday INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  next_run REAL,
  last_run REAL,
  last_error TEXT NOT NULL DEFAULT '',
  created_by INTEGER,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  credential_id TEXT NOT NULL UNIQUE,
  public_key TEXT NOT NULL,
  alg INTEGER NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL DEFAULT '',
  transports TEXT NOT NULL DEFAULT '[]',
  created REAL NOT NULL,
  last_used REAL
);
CREATE TABLE IF NOT EXISTS challenges (
  challenge TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  user_id INTEGER,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS client_certs (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  fingerprint TEXT NOT NULL UNIQUE,
  serial TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL DEFAULT '',
  not_after REAL,
  created REAL NOT NULL,
  created_by INTEGER,
  revoked REAL
);
"""
MIGRATIONS = ["ALTER TABLE test_runs ADD COLUMN schedule_id INTEGER",
              "ALTER TABLE users ADD COLUMN password_login INTEGER NOT NULL DEFAULT 1"]

# Limits of each plan (SaaS plan, Subscription section): monitors, journeys, shortest interval
PLANS = {
    "free": {"label": "Free", "monitors": 1, "journeys": 0, "min_interval": 15, "price_mad": 0},
    "starter": {"label": "Starter", "monitors": 12, "journeys": 2, "min_interval": 5, "price_mad": 990},
    "pro": {"label": "Pro", "monitors": 38, "journeys": 8, "min_interval": 1, "price_mad": 2900},
    "business": {"label": "Business", "monitors": 100, "journeys": 15, "min_interval": 1, "price_mad": 7900},
    "enterprise": {"label": "Enterprise", "monitors": 10000, "journeys": 10000, "min_interval": 1, "price_mad": None},
}
ROLES = ("owner", "operator", "admin", "member")
# owner: the platform, everything; operator: runs the platform (runners, tests, schedules, every
# client's space) but does not manage clients, plans or accounts; admin and member: a client's team.
STAFF = ("owner", "operator")


def slugify(name):
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40] or "client"


class DB:
    """One connection per thread; every write in a transaction."""

    def __init__(self, path):
        self.path = path
        self.local = threading.local()
        with self.tx() as c:
            c.executescript(SCHEMA + RUM_SCHEMA + HEALTH_SCHEMA)
            for sql in MIGRATIONS:   # databases created by an earlier version
                try:
                    c.execute(sql)
                except sqlite3.OperationalError:
                    pass

    def conn(self):
        c = getattr(self.local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            c.execute("PRAGMA journal_mode = WAL")
            self.local.conn = c
        return c

    def tx(self):
        return self.conn()

    def all(self, sql, args=()):
        return [dict(r) for r in self.conn().execute(sql, args)]

    def one(self, sql, args=()):
        row = self.conn().execute(sql, args).fetchone()
        return dict(row) if row else None

    def run(self, sql, args=()):
        c = self.conn()
        with c:
            cur = c.execute(sql, args)
        return cur.lastrowid

    def audit(self, user_id, org_id, action, detail=""):
        self.run("INSERT INTO audit (ts, user_id, org_id, action, detail) VALUES (?,?,?,?,?)",
                 (time.time(), user_id, org_id, action, detail[:500]))

    # Orgs
    def create_org(self, name, plan="starter"):
        base, n = slugify(name), 1
        slug = base
        while self.one("SELECT 1 FROM orgs WHERE slug=?", (slug,)):
            n += 1
            slug = f"{base}-{n}"
        return self.run("INSERT INTO orgs (name, slug, plan, created) VALUES (?,?,?,?)", (name, slug, plan, time.time()))

    def org(self, org_id):
        o = self.one("SELECT * FROM orgs WHERE id=?", (org_id,))
        if o:
            o["email_to"], o["whatsapp_to"] = json.loads(o["email_to"]), json.loads(o["whatsapp_to"])
        return o

    def monitors(self, org_id=None, active_only=False):
        q, args = "SELECT m.* FROM monitors m JOIN orgs o ON o.id = m.org_id WHERE 1=1", []
        if org_id is not None:
            q += " AND m.org_id=?"
            args.append(org_id)
        if active_only:
            q += " AND m.paused=0 AND o.active=1"
        return self.all(q + " ORDER BY m.name COLLATE NOCASE", args)


def check_id(monitor_row):
    """Name of a monitor in the history tables of the monitor package."""
    return f"m{monitor_row['id']}"


def to_check(row):
    """A monitors row as the dict the monitor package checks."""
    m = {"id": check_id(row), "name": row["name"], "type": row["type"], "url": row["url"],
         "interval_minutes": row["interval_minutes"], "timeout_seconds": row["timeout_seconds"],
         "keyword": row["keyword"], "expect_status": [row["expect_low"], row["expect_high"]],
         "ssl_warn_days": row["ssl_warn_days"]}
    if row["type"] == "journey" and row["journey"]:
        m["journey_data"] = json.loads(row["journey"])
    return m


def org_config(db, org, rows=None):
    """The configuration the monitor package expects, for one client."""
    rows = db.monitors(org["id"]) if rows is None else rows
    return {"monitors": [to_check(r) for r in rows],
            "alerts": {"failures_before_alert": org["failures_before_alert"], "timezone": "Africa/Casablanca",
                       "email_to": org["email_to"], "whatsapp_to": org["whatsapp_to"]}}
