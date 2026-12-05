"""Data Health hook: ingestion calls App.rum_health.observe() for every classified event, valid or rejected.

Placeholder: the Data Health work replaces NullHealth with the minute counters and the sample ring buffer."""


class NullHealth:
    def observe(self, project_id, event, code, now=None):
        """event: the event as received (a dict, or anything for a broken payload); when it is a dict,
        ingestion has set event["sdk_version"]. code: "VALID" or an ERR_* code. now: epoch seconds."""
        return None

    def flush(self):
        return None
