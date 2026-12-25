"""Example driver for a local model served by Ollama (http://localhost:11434). Nothing to pay.

Set OLLAMA_MODEL to a model you have pulled that supports tool calls. The default below is only an example.
The context size is set here because the default is small and a long tool result is cut off without warning.
Temperature is 0: the same request then gives the same answer every time, so running it twice proves nothing.
Your instructions must tell the model to end with the final object as JSON (see drivers/__init__.py).
Adjust freely: this is a starting point.
"""
import json
import os
import urllib.request

from drivers import parse_final

URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")


def as_schema(tool):
    names = tool["parameters"]
    return {"type": "function", "function": {
        "name": tool["name"], "description": tool["description"],
        "parameters": {"type": "object",
                       "properties": {name: {"type": rule["type"]} for name, rule in names.items()},
                       "required": [name for name, rule in names.items() if rule.get("required", True)]}}}


def as_message(message):
    if message["role"] == "assistant" and message.get("tool_calls"):
        return {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": call["name"], "arguments": call["arguments"]}} for call in message["tool_calls"]]}
    if message["role"] == "tool":
        return {"role": "tool", "tool_name": message["name"], "content": message["content"]}
    return {"role": message["role"], "content": message["content"]}


def complete(messages, tools):
    body = {"model": MODEL, "stream": False, "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [as_message(m) for m in messages], "tools": [as_schema(t) for t in tools]}
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        message = json.loads(response.read().decode())["message"]
    calls = message.get("tool_calls") or []
    if calls:
        return {"tool_calls": [{"name": call["function"]["name"], "arguments": call["function"].get("arguments") or {}}
                               for call in calls]}
    return {"final": parse_final(message.get("content", ""))}
