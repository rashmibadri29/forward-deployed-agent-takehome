"""For your own tests only. In the runs we score, the sandbox is off and every call here is refused.

reset(settings, maintenance)  start the day again with other CRM settings and other maintenance windows, e.g.
                              reset({"page_size": 2, "token_lifetime_seconds": 30,
                                     "rate_limit": {"calls": 4, "window_seconds": 30}},
                                    [{"system": "crm", "from": "11:00", "to": "11:20"},
                                     {"system": "docstore", "from": "14:00:00", "to": "14:02:30", "retry_after": 60}])
                              reset() goes back to the client's own settings.
data()                        the client's data and settings as the service holds them, to work out what a
                              request should give: {"settings", "crm", "documents", "directory"}
calls()                       the systems' own record of calls since the last reset
requests()                    the requests of the set the service was started with (always allowed)
"""
from client import connection


def reset(settings=None, maintenance=None):
    return connection.post("/sandbox/reset", {"settings": settings, "maintenance": maintenance})


def data():
    return connection.post("/sandbox/data")


def calls():
    return connection.post("/sandbox/calls")["calls"]


def requests():
    return connection.post("/requests")["requests"]
