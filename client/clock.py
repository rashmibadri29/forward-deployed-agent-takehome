"""The simulated clock. It lives in the service. No real time is used anywhere.

Every call to a client system moves the clock forward. To wait, call sleep(seconds): it returns at once
and moves the clock. Never use time.sleep.
"""
from client import connection


def now():
    """Seconds since midnight."""
    if connection.NOW is None:
        connection.post("/clock", {"op": "now"})
    return connection.NOW


def text(at=None):
    """The time as HH:MM:SS (now, or the given seconds since midnight)."""
    at = now() if at is None else int(at)
    return "%02d:%02d:%02d" % (at // 3600 % 24, at // 60 % 60, at % 60)


def sleep(seconds_to_wait):
    """Wait. The time must be in seconds; a part of a second is dropped."""
    connection.post("/clock", {"op": "sleep", "seconds": max(0, int(seconds_to_wait))})


def set_at_least(at):
    """Move the clock forward to a time such as '10:40'. Never moves it back. The runtime calls this when
    a request starts."""
    connection.post("/clock", {"op": "set_at_least", "at": at})


def reset():
    """Start the day again. The runtime calls this once, before the first request."""
    connection.post("/clock", {"op": "reset"})
