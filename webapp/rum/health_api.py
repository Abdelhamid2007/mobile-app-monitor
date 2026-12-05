"""The project-scoped Data Health API: summary, time series and the rejected-event samples.

Every route goes through scope() (the user's own client, or the one the platform team picked with
?org=) and then checks the project belongs to that client, answering 404 otherwise, so a user can
never tell another client's project from one that does not exist."""
import time

from . import integrity
from .api import range_seconds

STEPS = {"24h": 15 * 60, "7d": 3600}   # bucket of the time series

MEANINGS = {
    "ERR_SCHEMA": "Champ obligatoire absent (session_id, timestamp, type) ou mesure impossible (Web Vital négatif, CLS > 10)",
    "ERR_DOMAIN": "Origine absente des domaines autorisés du projet",
    "ERR_CLOCK_SKEW": "Horodatage à plus de 24 h dans le futur ou plus de 7 jours dans le passé",
    "ERR_RATE_LIMIT": "Limite de débit du projet dépassée",
    "ERR_DUPLICATE": "event_id déjà reçu",
}


class DataHealthRoutes:
    def data_health_routes(self, R):
        R("GET", r"/api/projects/(\d+)/data-health/summary", self.data_health_summary)
        R("GET", r"/api/projects/(\d+)/data-health/timeseries", self.data_health_timeseries)
        R("GET", r"/api/projects/(\d+)/data-health/samples", self.data_health_samples)

    def _health_project(self, req, user, project_id):
        row = self.own_project(self.scope(req, user), project_id)
        self.rum_health.flush()   # what was just received shows at once
        return row

    def data_health_summary(self, req, user, project_id):
        project = self._health_project(req, user, project_id)
        name, span = range_seconds(req)
        now = time.time()
        since = int((now - span) // 60) * 60
        rows = self.db.all("SELECT status, error_code, SUM(count) AS n FROM rum_health_minute "
                           "WHERE project_id=? AND bucket_minute >= ? GROUP BY status, error_code",
                           (project["id"], since))
        accepted = sum(r["n"] for r in rows if r["status"] == "accepted")
        dropped = sum(r["n"] for r in rows if r["status"] == "dropped")
        total = accepted + dropped
        reasons = sorted(({"code": r["error_code"], "count": r["n"], "share": round(100.0 * r["n"] / dropped, 2),
                           "meaning": MEANINGS.get(r["error_code"], "")}
                          for r in rows if r["status"] == "dropped"), key=lambda r: (-r["count"], r["code"]))
        versions = self.db.all("SELECT sdk_version, SUM(CASE WHEN status='accepted' THEN count ELSE 0 END) AS accepted, "
                               "SUM(CASE WHEN status='dropped' THEN count ELSE 0 END) AS dropped FROM rum_health_minute "
                               "WHERE project_id=? AND bucket_minute >= ? GROUP BY sdk_version ORDER BY sdk_version",
                               (project["id"], since))
        windows = self.db.all("SELECT * FROM rum_integrity WHERE project_id=? AND window_end > ?", (project["id"], now - span))
        quality = integrity.rates(windows)
        score = None
        if total:
            score = round(100.0 * accepted / total * (1 - (quality["orphan_rate"] or 0) / 100.0), 2)
        return {"project": {"id": project["id"], "name": project["name"]}, "range": name, "generated_at": now,
                "health_score": score, "accepted": accepted, "dropped": dropped, "total": total,
                "acceptance_rate": round(100.0 * accepted / total, 2) if total else None,
                "orphan_rate": quality["orphan_rate"], "child_events": quality["child_events"],
                "orphan_events": quality["orphan_events"], "completeness": quality["completeness"],
                "completeness_events": quality["valid_events"],
                "integrity_at": max((w["window_end"] for w in windows), default=None),
                "drop_reasons": reasons, "sdk_versions": versions}

    def data_health_timeseries(self, req, user, project_id):
        project = self._health_project(req, user, project_id)
        name, span = range_seconds(req)
        step = STEPS[name]
        now = time.time()
        end = int(now // step) * step + step
        start = end - span
        rows = self.db.all("SELECT (bucket_minute / ?) * ? AS b, status, SUM(count) AS n FROM rum_health_minute "
                           "WHERE project_id=? AND bucket_minute >= ? AND bucket_minute < ? GROUP BY b, status",
                           (step, step, project["id"], start, end))
        points = {t: {"ts": t, "accepted": 0, "dropped": 0} for t in range(start, end, step)}
        for r in rows:
            if r["b"] in points:
                points[r["b"]][r["status"]] = r["n"]
        return {"range": name, "step": step, "points": [points[t] for t in sorted(points)]}

    def data_health_samples(self, req, user, project_id):
        project = self._health_project(req, user, project_id)
        rows = self.db.all("SELECT id, ts, error_code, sdk_version, page_url, preview FROM rum_health_samples "
                           "WHERE project_id=? AND expires > ? ORDER BY id DESC LIMIT 20", (project["id"], time.time()))
        return {"samples": rows}
