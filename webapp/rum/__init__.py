"""Real User Monitoring: the browser SDK's ingestion, the projects and the data they collected."""
from . import health
from .api import RumApi
from .dedup import RecentIds
from .ingest import Ingest
from .ratelimit import RateLimiter


class RumRoutes(Ingest, RumApi):
    """Mixed into App: state of the ingestion (rate limiter, recent ids, Data Health) and the routes."""

    def rum_setup(self, R):
        self.rum_limiter = RateLimiter()
        self.rum_recent = RecentIds()
        self.rum_health = health.NullHealth()
        self.ingest_routes(R)
        self.rum_api_routes(R)
