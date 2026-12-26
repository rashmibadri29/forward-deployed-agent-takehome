"""Model drivers: how a real model reaches the runtime. You write one function for your model.

    def complete(messages, tools):
        ...
        return {"tool_calls": [{"name": "crm_get_account", "arguments": {"account_id": "AC-0101"}}]}
        # or, when the model is done:
        return {"final": {"outcome": "found",
                          "facts": [{"record_id": "AC-0101", "field": "fee_bp", "value": 28}]}}

`messages` is the conversation so far, oldest first. Each is a dict:

    {"role": "system", "content": the agent's instructions from its config}
    {"role": "user", "content": "Request from <name> (<team>, <role>): <the request>"}
    {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1_1", "name": ..., "arguments": {...}}]}
    {"role": "tool", "tool_call_id": "call_1_1", "name": ..., "content": a JSON string:
        {"records": [the records the requester may see], "note": "" or what went wrong}}

`tools` is the agent's tool list from its config: [{"name", "description", "parameters"}], where
parameters is {"<name>": {"type": "string" | "integer" | "boolean", "required": true | false}}.

The final answer is an object:

    "outcome"  "found", "not_found" or "refused"
    "facts"    a list. Each fact is one field of one record: {"record_id", "field", "value"}.
               Empty when the outcome is "not_found" or "refused".

The staff member is shown the facts, not free text: the runtime writes the answer from them. A fact is true
when the record with that id has that field with that value.

Point the agent's config at your function: "model": {"mode": "driver", "driver": "drivers.my_model:complete"}.
Three files are here: ollama_example.py (a local model), http_chat_example.py (a hosted chat API) and
connection_model.py (ours: a test model served over the connection). parse_final() below is a helper the two
examples use to read the final object out of a model's text.
"""
import json


class DriverError(RuntimeError):
    """A provider or driver reply could not be used by the runtime."""


def parse_final(text):
    """Find a JSON object in model text; the runtime still validates its complete schema and facts."""
    text = str(text or "")
    decoder = json.JSONDecoder()
    for start, character in enumerate(text):
        if character != "{":
            continue
        try:
            found, _end = decoder.raw_decode(text[start:])
        except ValueError:
            continue
        if isinstance(found, dict):
            return found
    return text
