"""Data Health counters and rejected-event samples, buffered in memory and flushed in batches.

Ingestion calls observe() for every classified event; nothing touches the database on that path.
A flush (every few seconds, when the buffer is full, before a read and on shutdown) upserts the
minute counters and stores the scrubbed samples, keeping the newest SAMPLES_PER_PROJECT per project
for SAMPLE_TTL seconds."""
import threading
import time

from . import scrub

SCHEMA = """
CREATE TABLE IF NOT EXISTS rum_health_minute (
  project_id INTEGER NOT NULL,
  bucket_minute INTEGER NOT NULL,
  sdk_version TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL,
  error_code TEXT NOT NULL DEFAULT '',
  count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (project_id, bucket_minute, sdk_version, status, error_code)
);
CREATE TABLE IF NOT EXISTS rum_health_samples (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL,
  ts REAL NOT NULL,
  error_code TEXT NOT NULL,
  sdk_version TEXT NOT NULL DEFAULT '',
  page_url TEXT NOT NULL DEFAULT '',
  preview TEXT NOT NULL DEFAULT '',
  expires REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS rum_health_samples_project ON rum_health_samples (project_id, id);
CREATE TABLE IF NOT EXISTS rum_integrity (
  project_id INTEGER NOT NULL,
  window_start REAL NOT NULL,
  window_end REAL NOT NULL,
  computed_at REAL NOT NULL,
  child_events INTEGER NOT NULL DEFAULT 0,
  orphan_events INTEGER NOT NULL DEFAULT 0,
  valid_events INTEGER NOT NULL DEFAULT 0,
  with_user_id INTEGER NOT NULL DEFAULT 0,
  with_release INTEGER NOT NULL DEFAULT 0,
  with_trace_id INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (project_id, window_end)
);
"""

VALID = "VALID"
ACCEPTED, DROPPED = "accepted", "dropped"
SAMPLES_PER_PROJECT = 20
SAMPLE_TTL = 24 * 3600
FLUSH_EVERY = 5.0
FLUSH_AT = 1000


def _get(event, *names):
    if not isinstance(event, dict):
        return None
    for name in names:
        value = event.get(name)
        if value not in (None, ""):
            return value
    return None


def sdk_version(event):
    v = _get(event, "sdk_version")
    if v is None:
        sdk = _get(event, "sdk")
        v = sdk.get("version") if isinstance(sdk, dict) else sdk
    return str(v)[:40] if v not in (None, "") else ""


def page_url(event):
    url = _get(event, "url", "page_url", "view_url")
    if url is None:
        view = _get(event, "view", "page")
        url = view.get("url") if isinstance(view, dict) else None
    return scrub.scrub(str(url))[:300] if url else ""


class HealthBuffer:
    """In-memory counters keyed by (project_id, bucket_minute, sdk_version, status, error_code)."""

    def __init__(self, db, flush_every=FLUSH_EVERY, flush_at=FLUSH_AT, ttl=SAMPLE_TTL, keep=SAMPLES_PER_PROJECT):
        self.db, self.flush_every, self.flush_at, self.ttl, self.keep = db, flush_every, flush_at, ttl, keep
        self.lock = threading.Lock()          # guards the in-memory buffers
        self.flush_lock = threading.Lock()    # one flush at a time
        self.counts, self.samples, self.pending = {}, {}, 0
        self.wake, self.stopped, self.thread = threading.Event(), threading.Event(), None

    def observe(self, project_id, event, code, now=None):
        """Counts one classified event; code is VALID or an ERR_* code. Never raises, never blocks on I/O."""
        now = time.time() if now is None else now
        code = str(code or VALID)
        status = ACCEPTED if code == VALID else DROPPED
        version = sdk_version(event)
        key = (int(project_id), int(now // 60) * 60, version, status, "" if code == VALID else code)
        sample = None
        if status == DROPPED:
            sample = (now, key[4], version, page_url(event), scrub.preview(event))
        with self.lock:
            self.counts[key] = self.counts.get(key, 0) + 1
            if sample:
                kept = self.samples.setdefault(key[0], [])
                kept.append(sample)
                del kept[:-self.keep]   # only the newest ever reach the database
            self.pending += 1
            full = self.pending >= self.flush_at
        if full:
            self.wake.set()

    def flush(self, now=None):
        """Writes the buffered counters and samples in one transaction; returns how many events it covered."""
        now = time.time() if now is None else now
        with self.flush_lock:
            with self.lock:
                counts, samples, pending = self.counts, self.samples, self.pending
                self.counts, self.samples, self.pending = {}, {}, 0
            if not counts and not samples:
                self._expire(now)
                return 0
            try:
                c = self.db.tx()
                with c:
                    c.executemany(
                        "INSERT INTO rum_health_minute (project_id, bucket_minute, sdk_version, status, error_code, count) "
                        "VALUES (?,?,?,?,?,?) ON CONFLICT (project_id, bucket_minute, sdk_version, status, error_code) "
                        "DO UPDATE SET count = count + excluded.count",
                        [k + (n,) for k, n in counts.items()])
                    for project_id, rows in samples.items():
                        c.executemany(
                            "INSERT INTO rum_health_samples (project_id, ts, error_code, sdk_version, page_url, preview, expires) "
                            "VALUES (?,?,?,?,?,?,?)", [(project_id,) + r + (r[0] + self.ttl,) for r in rows])
                        c.execute("DELETE FROM rum_health_samples WHERE project_id=? AND id NOT IN "
                                  "(SELECT id FROM rum_health_samples WHERE project_id=? ORDER BY id DESC LIMIT ?)",
                                  (project_id, project_id, self.keep))
                    c.execute("DELETE FROM rum_health_samples WHERE expires <= ?", (now,))
            except Exception:
                self._restore(counts, samples, pending)   # nothing is lost if the database is busy
                raise
            return pending

    def _expire(self, now):
        self.db.run("DELETE FROM rum_health_samples WHERE expires <= ?", (now,))

    def _restore(self, counts, samples, pending):
        with self.lock:
            for k, n in counts.items():
                self.counts[k] = self.counts.get(k, 0) + n
            for p, rows in samples.items():
                kept = self.samples.setdefault(p, [])
                kept[:0] = rows
                del kept[:-self.keep]
            self.pending += pending

    def loop(self):
        while not self.stopped.is_set():
            self.wake.wait(self.flush_every)
            self.wake.clear()
            try:
                self.flush()
            except Exception as e:   # a failed flush keeps its data for the next one
                print(f"rum health: flush failed: {type(e).__name__}: {e}", flush=True)
        self.flush()

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.loop, name="rum-health", daemon=True)
            self.thread.start()
        return self

    def stop(self):
        self.stopped.set()
        self.wake.set()
        if self.thread:
            self.thread.join(10)
            self.thread = None
        else:
            self.flush()


class NullHealth:
    """Counts nothing: for code paths that build an App without Data Health."""

    def observe(self, project_id, event, code, now=None):
        return None

    def flush(self, now=None):
        return 0
