"""History of the checks in SQLite: every result, the incidents, and availability over a period."""
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
  id INTEGER PRIMARY KEY,
  monitor TEXT NOT NULL,
  ts REAL NOT NULL,
  ok INTEGER NOT NULL,
  status INTEGER,
  ms INTEGER,
  error TEXT,
  ssl_days REAL
);
CREATE INDEX IF NOT EXISTS checks_monitor_ts ON checks (monitor, ts);
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY,
  monitor TEXT NOT NULL,
  started REAL NOT NULL,
  ended REAL,
  cause TEXT
);
CREATE TABLE IF NOT EXISTS notices (
  monitor TEXT NOT NULL,
  kind TEXT NOT NULL,
  ts REAL NOT NULL,
  PRIMARY KEY (monitor, kind)
);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        columns = {r[1] for r in self.db.execute("PRAGMA table_info(checks)")}
        if "steps" not in columns:   # databases made before journeys
            with self.db:
                self.db.execute("ALTER TABLE checks ADD COLUMN steps TEXT")

    def close(self):
        self.db.close()

    def add_check(self, monitor, result, ts=None):
        ts = time.time() if ts is None else ts
        with self.db:
            self.db.execute("INSERT INTO checks (monitor, ts, ok, status, ms, error, ssl_days, steps) "
                            "VALUES (?,?,?,?,?,?,?,?)",
                            (monitor, ts, int(bool(result["ok"])), result.get("status"), result.get("ms"),
                             result.get("error") or "", result.get("ssl_days"),
                             json.dumps(result["steps"], ensure_ascii=False) if result.get("steps") else None))
        return ts

    def last_checks(self, monitor, n):
        rows = self.db.execute("SELECT * FROM checks WHERE monitor=? ORDER BY ts DESC, id DESC LIMIT ?", (monitor, n))
        return [dict(r) for r in rows]

    def last_ts(self, monitor):
        row = self.db.execute("SELECT MAX(ts) FROM checks WHERE monitor=?", (monitor,)).fetchone()
        return row[0]

    def open_incident(self, monitor):
        row = self.db.execute("SELECT * FROM incidents WHERE monitor=? AND ended IS NULL ORDER BY started DESC LIMIT 1",
                              (monitor,)).fetchone()
        return dict(row) if row else None

    def start_incident(self, monitor, started, cause):
        with self.db:
            cur = self.db.execute("INSERT INTO incidents (monitor, started, cause) VALUES (?,?,?)", (monitor, started, cause))
        return cur.lastrowid

    def end_incident(self, incident_id, ended):
        with self.db:
            self.db.execute("UPDATE incidents SET ended=? WHERE id=?", (ended, incident_id))

    def incidents(self, monitor=None, since=0.0):
        q, args = "SELECT * FROM incidents WHERE (ended IS NULL OR ended >= ?)", [since]
        if monitor:
            q += " AND monitor=?"
            args.append(monitor)
        return [dict(r) for r in self.db.execute(q + " ORDER BY started DESC", args)]

    def last_notice(self, monitor, kind):
        row = self.db.execute("SELECT ts FROM notices WHERE monitor=? AND kind=?", (monitor, kind)).fetchone()
        return row[0] if row else None

    def set_notice(self, monitor, kind, ts):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO notices (monitor, kind, ts) VALUES (?,?,?)", (monitor, kind, ts))

    def stats(self, monitor, since, until=None):
        """Availability (% of checks that passed), number of checks and response times since a time."""
        until = time.time() if until is None else until
        row = self.db.execute("SELECT COUNT(*), SUM(ok), AVG(CASE WHEN ok THEN ms END) FROM checks "
                              "WHERE monitor=? AND ts>=? AND ts<?", (monitor, since, until)).fetchone()
        total, passed, avg_ms = row[0], row[1] or 0, row[2]
        times = [r[0] for r in self.db.execute("SELECT ms FROM checks WHERE monitor=? AND ts>=? AND ts<? AND ok "
                                               "AND ms IS NOT NULL ORDER BY ms", (monitor, since, until))]
        p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))] if times else None
        return {"checks": total, "passed": passed,
                "uptime": round(100.0 * passed / total, 3) if total else None,
                "avg_ms": round(avg_ms) if avg_ms is not None else None, "p95_ms": p95}
