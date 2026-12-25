"""The two ways a model reaches the runtime.

Scripted: config "model": {"mode": "scripted"}. For each request the service holds the tool calls a model
proposed; the runtime asks for them over the connection. Nothing is sent to a real model.

Real: config "model": {"mode": "driver", "driver": "drivers.my_model:complete"}. The runtime calls your
function once per turn. See drivers/__init__.py for what it gets and what it returns. The environment
variable MODEL_DRIVER, if set, names another driver: we use it to drive your agent with our own test models.
"""
import importlib
import os

from client import connection


def scripted_calls(request_id, proposals=None):
    """The calls the scripted model proposes for one request (or the ones a test handed in)."""
    if proposals is not None:
        return list(proposals.get(request_id, []))
    return connection.post("/model/propose", {"request_id": request_id})["calls"]


def load_driver(config):
    module, function = (os.environ.get("MODEL_DRIVER") or config["model"]["driver"]).split(":")
    return getattr(importlib.import_module(module), function)
