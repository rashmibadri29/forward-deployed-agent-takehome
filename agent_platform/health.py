"""Per-run accounting for calls received by client systems."""
from collections import Counter, defaultdict


SYSTEMS = ("crm", "docstore", "directory")


class HealthMetrics:
    def __init__(self):
        self.reset()

    def reset(self):
        self.systems = {name: {"calls": 0, "failed_calls": 0, "retries": 0} for name in SYSTEMS}
        self.request_calls = defaultdict(int)
        self._request_id = None

    def begin_request(self, request_id):
        self._request_id = request_id

    def end_request(self):
        self._request_id = None

    def record(self, system, status, retry=False):
        if system not in self.systems:
            return
        stats = self.systems[system]
        stats["calls"] += 1
        if status not in (200, 404):
            stats["failed_calls"] += 1
        if retry:
            stats["retries"] += 1
        if self._request_id is not None:
            self.request_calls[self._request_id] += 1


metrics = HealthMetrics()
