"""The 15-minute integrity job: orphan rate and field completeness of each project's valid events.

Each run covers the time since the previous run of the same project (at most MAX_LOOKBACK), so the
stored windows follow each other without gaps or overlap and any range can be summed exactly:
orphan rate = sum(orphan_events) / sum(child_events), completeness = sum(with_x) / sum(valid_events)."""
import time

EVERY = 15 * 60
MAX_LOOKBACK = 7 * 86400
KEEP = 30 * 86400
CHILD_TYPES = ("error", "resource", "action")


def _columns(db, table):
    return {r["name"] for r in db.all(f"PRAGMA table_info({table})")}


def _time_column(db):
    """When the server received the event if the table records it, else the event's own timestamp."""
    cols = _columns(db, "rum_events")
    for name in ("received", "received_at", "ingested", "ingested_at", "ts"):
        if name in cols:
            return name
    raise RuntimeError("rum_events has no time column")


def _scale(db, column):
    """Seconds per unit of the time column: event timestamps may be stored in milliseconds."""
    row = db.one(f"SELECT MAX({column}) AS t FROM rum_events")
    return 1000.0 if row and row["t"] and row["t"] > 1e11 else 1.0


def _filled(column):
    return f"SUM(CASE WHEN e.{column} IS NOT NULL AND e.{column} <> '' THEN 1 ELSE 0 END)"


def measure(db, project_id, start, end):
    """Counts over the valid events of a project received in [start, end)."""
    col = _time_column(db)
    k = _scale(db, col)
    cols = _columns(db, "rum_events")
    release = "release" if "release" in cols else "app_version"
    args = (project_id, start * k, end * k)
    marks = ",".join("?" * len(CHILD_TYPES))
    child = db.one(
        f"SELECT COUNT(*) AS n, SUM(CASE WHEN s.session_id IS NULL OR (e.view_id IS NOT NULL AND e.view_id <> '' "
        f"AND v.view_id IS NULL) THEN 1 ELSE 0 END) AS orphans "
        f"FROM rum_events e "
        f"LEFT JOIN rum_sessions s ON s.project_id = e.project_id AND s.session_id = e.session_id "
        f"LEFT JOIN rum_views v ON v.project_id = e.project_id AND v.view_id = e.view_id "
        f"WHERE e.project_id=? AND e.{col} >= ? AND e.{col} < ? AND e.type IN ({marks})", args + CHILD_TYPES)
    fields = db.one(
        f"SELECT COUNT(*) AS n, {_filled('user_id')} AS u, {_filled(release)} AS r, {_filled('trace_id')} AS t "
        f"FROM rum_events e WHERE e.project_id=? AND e.{col} >= ? AND e.{col} < ?", args)
    return {"child_events": child["n"] or 0, "orphan_events": child["orphans"] or 0,
            "valid_events": fields["n"] or 0, "with_user_id": fields["u"] or 0,
            "with_release": fields["r"] or 0, "with_trace_id": fields["t"] or 0}


def compute(db, project_id, window_start, now):
    """Measures [window_start, now) for one project and stores it; returns the row."""
    row = dict(measure(db, project_id, window_start, now), project_id=project_id, window_start=window_start,
               window_end=now, computed_at=time.time())
    db.run("INSERT OR REPLACE INTO rum_integrity (project_id, window_start, window_end, computed_at, child_events, "
           "orphan_events, valid_events, with_user_id, with_release, with_trace_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
           tuple(row[k] for k in ("project_id", "window_start", "window_end", "computed_at", "child_events",
                                  "orphan_events", "valid_events", "with_user_id", "with_release", "with_trace_id")))
    return row


def run_all(db, now=None):
    """One run of the job for every project; returns how many projects it measured."""
    now = time.time() if now is None else now
    done = 0
    for p in db.all("SELECT id FROM rum_projects"):
        last = db.one("SELECT MAX(window_end) AS t FROM rum_integrity WHERE project_id=?", (p["id"],))["t"]
        start = max(last if last is not None else now - EVERY, now - MAX_LOOKBACK)
        if now > start:
            compute(db, p["id"], start, now)
            done += 1
    purge(db, now)
    return done


def purge(db, now):
    """Data Health rows older than 30 days."""
    db.run("DELETE FROM rum_integrity WHERE window_end < ?", (now - KEEP,))
    db.run("DELETE FROM rum_health_minute WHERE bucket_minute < ?", (now - KEEP,))
    db.run("DELETE FROM rum_health_samples WHERE expires <= ?", (now,))


def rates(rows):
    """Orphan rate and completeness (percentages, None without data) summed over integrity rows."""
    total = {k: sum(r[k] for r in rows) for k in ("child_events", "orphan_events", "valid_events", "with_user_id",
                                                  "with_release", "with_trace_id")}
    pct = lambda n, d: round(100.0 * n / d, 2) if d else None   # noqa: E731
    return {"orphan_rate": pct(total["orphan_events"], total["child_events"]),
            "child_events": total["child_events"], "orphan_events": total["orphan_events"],
            "valid_events": total["valid_events"],
            "completeness": {"user_id": pct(total["with_user_id"], total["valid_events"]),
                             "release": pct(total["with_release"], total["valid_events"]),
                             "trace_id": pct(total["with_trace_id"], total["valid_events"])}}
