"""Runs the checks of every active client in the background, like `python3 -m monitor run`."""
import contextlib
import io
import os
import threading
import time

from monitor import cli as monitor_cli
from monitor.store import Store

from . import db as dbm
from . import logic, ops
from .rum import integrity


class Scheduler:
    def __init__(self, db, every=30, capture_dir=None, env=None):
        self.db, self.every = db, every
        self.env = os.environ if env is None else env
        self.capture_dir = capture_dir or os.path.join(os.path.dirname(os.path.abspath(db.path)), "captures")
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.state = {"started": None, "last_round": None, "last_duration_s": None, "rounds": 0,
                      "checks_last_round": 0, "errors": 0, "last_error": "", "campaigns_launched": 0,
                      "last_integrity": None}

    def round(self, now=None):
        now = time.time() if now is None else now
        started = time.monotonic()
        store, done, errors = Store(self.db.path), 0, 0
        try:
            for org in self.db.all("SELECT id FROM orgs WHERE active=1"):
                org = self.db.org(org["id"])
                rows = self.db.monitors(org["id"], active_only=True)
                if not rows:
                    continue
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        done += len(monitor_cli.run_checks(dbm.org_config(self.db, org, rows), store, now=now,
                                                           capture_dir=self.capture_dir))
                except Exception as e:   # one client's problem never stops the others
                    errors += 1
                    with self.lock:
                        self.state["last_error"] = f"{org['slug']}: {type(e).__name__}: {e}"[:300]
            try:   # scheduled AI test campaigns
                launched = ops.run_due_schedules(self.db, self.env, now)
            except Exception as e:
                launched, errors = 0, errors + 1
                with self.lock:
                    self.state["last_error"] = f"campagnes: {type(e).__name__}: {e}"[:300]
            try:   # business logic tests: continuous, weekly, before a peak
                logic.run_due(self.db, self.env, now)
            except Exception as e:
                errors += 1
                with self.lock:
                    self.state["last_error"] = f"logique métier: {type(e).__name__}: {e}"[:300]
            if now - (self.state["last_integrity"] or 0) >= integrity.EVERY:   # RUM Data Health, every 15 min
                try:
                    integrity.run_all(self.db, now)
                    with self.lock:
                        self.state["last_integrity"] = now
                except Exception as e:
                    errors += 1
                    with self.lock:
                        self.state["last_error"] = f"intégrité RUM: {type(e).__name__}: {e}"[:300]
        finally:
            store.close()
        with self.lock:
            self.state.update(last_round=now, last_duration_s=round(time.monotonic() - started, 2),
                              rounds=self.state["rounds"] + 1, checks_last_round=done,
                              errors=self.state["errors"] + errors,
                              campaigns_launched=self.state["campaigns_launched"] + launched)
        return done

    def loop(self):
        with self.lock:
            self.state["started"] = time.time()
        while not self.stop_event.is_set():
            try:
                self.round()
            except Exception as e:
                with self.lock:
                    self.state["errors"] += 1
                    self.state["last_error"] = f"{type(e).__name__}: {e}"[:300]
            self.stop_event.wait(self.every)

    def start(self):
        threading.Thread(target=self.loop, name="scheduler", daemon=True).start()

    def snapshot(self):
        with self.lock:
            return dict(self.state, every_s=self.every)
