"""Real User Monitoring: the browser SDK's ingestion, the projects and the data they collected."""
from . import health
from .api import RumApi
from .dedup import RecentIds
from .health_api import DataHealthRoutes
from .ingest import Ingest
from .ratelimit import RateLimiter


class RumRoutes(Ingest, RumApi, DataHealthRoutes):
    """Mixed into App: state of the ingestion (rate limiter, recent ids, Data Health) and the routes."""

    def rum_setup(self, R):
        self.rum_limiter = RateLimiter()
        self.rum_recent = RecentIds()
        self.rum_health = health.HealthBuffer(self.db)   # started by `serve`; tests flush it
        self.ingest_routes(R)
        self.rum_api_routes(R)
        self.data_health_routes(R)
