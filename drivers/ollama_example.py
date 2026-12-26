"""Example driver for a local model served by Ollama (http://localhost:11434). Nothing to pay.

Set OLLAMA_MODEL to a model you have pulled that supports tool calls. The default below is only an example.
The context size is set here because the default is small and a long tool result is cut off without warning.
Temperature is 0: the same request then gives the same answer every time, so running it twice proves nothing.
Your instructions must tell the model to end with the final object as JSON (see drivers/__init__.py).
Adjust freely: this is a starting point.
"""
import json
import os
import urllib.error
import urllib.request

from drivers import DriverError, parse_final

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
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        raise DriverError("Ollama returned HTTP %d" % error.code) from error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise DriverError("Ollama request failed") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("message"), dict):
        raise DriverError("Ollama returned a malformed response")
    message = payload["message"]
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list):
        raise DriverError("Ollama returned malformed tool calls")
    if calls:
        converted = []
        for call in calls:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                raise DriverError("Ollama returned a malformed tool call")
            arguments = function.get("arguments", {})
            if not isinstance(arguments, dict):
                raise DriverError("Ollama returned malformed tool arguments")
            converted.append({"name": function["name"], "arguments": arguments})
        return {"tool_calls": converted}
    if not isinstance(message.get("content"), str):
        raise DriverError("Ollama returned no final content")
    return {"final": parse_final(message["content"])}
