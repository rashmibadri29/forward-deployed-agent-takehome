"""The client's systems from the command line, for code that is not Python. Prints JSON.

Start the service first, in another terminal:   python3 service/serve.py day
Then, with CLIENT_URL set to the address it printed (default http://127.0.0.1:8765):

    python3 client/cli.py credentials
    python3 client/cli.py requests
    python3 client/cli.py crm token client_id=... client_secret=...
    python3 client/cli.py crm list_accounts access_token=... owner_team=Sales
    python3 client/cli.py docstore search text=onboarding
    python3 client/cli.py directory get_person email=someone@example.com
    python3 client/cli.py clock now | sleep 30 | set_at_least 10:40 | reset
    python3 client/cli.py propose R01            the scripted model's calls for one request

From another language you can also send the same JSON over HTTP yourself: see client/connection.py.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("CLIENT_URL", "http://127.0.0.1:8765")

from client import clock, connection, env  # noqa: E402


def main(argv):
    if len(argv) < 1 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "credentials":
        print(json.dumps(env.credentials()))
    elif argv[0] == "requests":
        print(json.dumps(connection.post("/requests")))
    elif argv[0] == "propose":
        print(json.dumps(connection.post("/model/propose", {"request_id": argv[1]})))
    elif argv[0] == "clock":
        action = argv[1] if len(argv) > 1 else "now"
        if action == "sleep":
            clock.sleep(int(argv[2]))
        elif action == "set_at_least":
            clock.set_at_least(argv[2])
        elif action == "reset":
            clock.reset()
        connection.NOW = None
        print(json.dumps({"now": clock.text(), "seconds": clock.now()}))
    elif len(argv) >= 2:
        print(json.dumps(connection.call(argv[0], argv[1], **dict(pair.split("=", 1) for pair in argv[2:]))))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
