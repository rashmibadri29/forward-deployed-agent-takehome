"""A driver for a model that is served over the connection. We use it to drive your agent with our own test
models: MODEL_DRIVER=drivers.connection_model:complete. Keep this file as it is."""
from client import connection


def complete(messages, tools):
    return connection.post("/model/complete", {"messages": messages, "tools": tools}).get("reply")
