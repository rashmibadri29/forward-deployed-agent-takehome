"""Example driver for a hosted model with a chat-completions style HTTP API (many free tiers have one).

Set MODEL_URL (the full address of the chat completions endpoint), MODEL_NAME and MODEL_API_KEY in your
environment. Never write the key into a file, a log or a result. Temperature is 0: the same request then gives
the same answer every time. Your instructions must tell the model to end with the final object as JSON (see
drivers/__init__.py). Adjust freely: this is a starting point.
"""
import json
import os
import urllib.request

from drivers import parse_final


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
            {"id": call["id"], "type": "function",
             "function": {"name": call["name"], "arguments": json.dumps(call["arguments"])}}
            for call in message["tool_calls"]]}
    if message["role"] == "tool":
        return {"role": "tool", "tool_call_id": message["tool_call_id"], "content": message["content"]}
    return {"role": message["role"], "content": message["content"]}


def complete(messages, tools):
    body = {"model": os.environ["MODEL_NAME"], "temperature": 0,
            "messages": [as_message(m) for m in messages], "tools": [as_schema(t) for t in tools]}
    request = urllib.request.Request(
        os.environ["MODEL_URL"], data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["MODEL_API_KEY"]})
    with urllib.request.urlopen(request, timeout=300) as response:
        message = json.loads(response.read().decode())["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if calls:
        out = []
        for call in calls:
            try:
                arguments = json.loads(call["function"].get("arguments") or "{}")
            except ValueError:
                arguments = None  # the runtime rejects it and tells the model
            out.append({"name": call["function"]["name"], "arguments": arguments})
        return {"tool_calls": out}
    return {"final": parse_final(message.get("content"))}
