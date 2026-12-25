"""The credentials the client issued to this deployment, and a small time helper."""
from client import connection


def credentials():
    """The client id and client secret. Fake, but treat them as real: never in a log, a result or a report."""
    return connection.post("/credentials")


def seconds(text):
    """'13:05' or '13:05:30' as seconds since midnight."""
    parts = [int(p) for p in text.split(":")] + [0]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]
