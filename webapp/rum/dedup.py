"""Recently seen (project_id, event_id): a bounded in-memory set in front of the database's unique key."""
import threading
from collections import OrderedDict


class RecentIds:
    def __init__(self, size=200_000):
        self.size, self.lock, self.seen = size, threading.Lock(), OrderedDict()

    def add(self, project_id, event_id):
        """True when new, False when already seen."""
        key = (project_id, event_id)
        with self.lock:
            if key in self.seen:
                self.seen.move_to_end(key)
                return False
            self.seen[key] = None
            if len(self.seen) > self.size:
                self.seen.popitem(last=False)
            return True

    def forget(self, project_id, event_id):
        with self.lock:
            self.seen.pop((project_id, event_id), None)
