"""Tables of Real User Monitoring (RUM), in the application's SQLite file.

Every key that names a session, a view or an event starts with project_id: the same session_id sent
with another project's key is another row, never the same one."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS rum_projects (
  id INTEGER PRIMARY KEY,
  org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  api_key TEXT NOT NULL UNIQUE,
  allowed_domains TEXT NOT NULL DEFAULT '[]',
  rate_per_min INTEGER NOT NULL DEFAULT 600,
  burst INTEGER NOT NULL DEFAULT 200,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rum_sessions (
  project_id INTEGER NOT NULL REFERENCES rum_projects(id) ON DELETE CASCADE,
  session_id TEXT NOT NULL,
  started REAL NOT NULL,
  last_seen REAL NOT NULL,
  user_id TEXT,
  release TEXT,
  sdk_version TEXT,
  PRIMARY KEY (project_id, session_id)
);
CREATE TABLE IF NOT EXISTS rum_views (
  project_id INTEGER NOT NULL REFERENCES rum_projects(id) ON DELETE CASCADE,
  view_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  url TEXT NOT NULL DEFAULT '',
  ts REAL NOT NULL,
  lcp REAL, fcp REAL, cls REAL, inp REAL, ttfb REAL, fid REAL,
  PRIMARY KEY (project_id, view_id)
);
CREATE TABLE IF NOT EXISTS rum_events (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES rum_projects(id) ON DELETE CASCADE,
  event_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  view_id TEXT,
  type TEXT NOT NULL,
  ts REAL NOT NULL,
  received REAL NOT NULL,
  user_id TEXT,
  release TEXT,
  trace_id TEXT,
  sdk_version TEXT,
  url TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}',
  UNIQUE (project_id, event_id)
);
CREATE INDEX IF NOT EXISTS rum_events_ts ON rum_events(project_id, ts);
CREATE INDEX IF NOT EXISTS rum_events_session ON rum_events(project_id, session_id);
CREATE INDEX IF NOT EXISTS rum_events_type ON rum_events(project_id, type, ts);
CREATE INDEX IF NOT EXISTS rum_views_session ON rum_views(project_id, session_id);
CREATE INDEX IF NOT EXISTS rum_sessions_seen ON rum_sessions(project_id, last_seen);
"""
