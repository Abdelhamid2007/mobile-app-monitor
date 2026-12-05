"""Token bucket per project, in memory (one application process, as deployed with Docker)."""
import threading
import time


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.buckets = {}   # project_id -> [tokens, last refill]

    def take(self, project_id, n, rate_per_min, burst):
        """How many of n events may pass now (0..n); each one spends a token."""
        now = self.clock()
        cap = max(1, int(burst))
        with self.lock:
            tokens, last = self.buckets.get(project_id, (float(cap), now))
            tokens = min(cap, tokens + (now - last) * rate_per_min / 60.0)
            allowed = min(n, int(tokens))
            self.buckets[project_id] = [tokens - allowed, now]
        return allowed

    def reset(self, project_id=None):
        with self.lock:
            if project_id is None:
                self.buckets.clear()
            else:
                self.buckets.pop(project_id, None)
