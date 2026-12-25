"""Run a set of requests through an agent.

    python3 run_day.py day <out folder>                                    the day, with deployment/config.json
    python3 run_day.py finance <out folder> deployment/finance_agent.json  the Finance requests

Writes <out folder>/results.jsonl and run.log (and what your deployment adds, such as health.json).

The requests, the client's systems and the scripted model all come over the connection. If CLIENT_URL is
set, that service is used: this is how we run your code, with another client behind the address. If it is
not set, the service in this pack is started for the named set, and its own record of calls is written to
<out folder>/client_calls.jsonl when the run is over.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from client import connection  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    set_name, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    if not os.environ.get("CLIENT_URL"):
        connection.start_local(set_name, record=os.path.join(os.path.abspath(out), "client_calls.jsonl"))
    from agent_platform.runtime import run_day  # noqa: E402
    results = run_day(out, sys.argv[3] if len(sys.argv) == 4 else None)
    for status in ("answered", "refused", "source_unavailable"):
        print("%-18s %d" % (status, sum(1 for r in results if r["status"] == status)))
