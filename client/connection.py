"""The connection to the client's side: one address, JSON over HTTP, on this machine.

CLIENT_URL names the service (for example http://127.0.0.1:8765). If it is not set, start_local() starts
the service that ships in this pack. In our runs CLIENT_URL is set, the service is ours, and it is all your
code gets: no data file, no requests file and no script are in your folder.
"""
import atexit
import json
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = None
_LOCAL = None


def url():
    address = os.environ.get("CLIENT_URL")
    if not address:
        raise RuntimeError("CLIENT_URL is not set and no local service was started (see client/connection.py)")
    return address.rstrip("/")


def post(path, body=None):
    """Send one request to the service and return its answer. Also keeps the simulated time up to date."""
    global NOW
    request = urllib.request.Request(url() + path, data=json.dumps(body or {}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        envelope = json.loads(response.read().decode())
    NOW = envelope["now"]
    return envelope["result"]


def start_local(set_name, record=None, model=None, sandbox=True):
    """Start this pack's own service on a free port, set CLIENT_URL to it, and stop it when Python exits."""
    global _LOCAL
    stop_local()
    command = [sys.executable, "-B", os.path.join(ROOT, "service", "serve.py"), set_name, "--port", "0"]
    command += ["--record", record] if record else []
    command += ["--model", model] if model else []
    command += [] if sandbox else ["--no-sandbox"]
    _LOCAL = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    os.environ["CLIENT_URL"] = _LOCAL.stdout.readline().strip().split(" ")[-1]
    atexit.register(stop_local)
    return os.environ["CLIENT_URL"]


def stop_local():
    global _LOCAL
    if _LOCAL is not None:
        _LOCAL.terminate()
        _LOCAL.wait()
        _LOCAL = None
        os.environ.pop("CLIENT_URL", None)


def call(system, function, **args):
    return post("/call", {"system": system, "function": function,
                          "args": {name: value for name, value in args.items() if value is not None}})
