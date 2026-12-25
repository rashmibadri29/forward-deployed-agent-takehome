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


def parse_final(text):
    """The final object found in a model's text, or the text itself if there is none. What to do with a reply
    that is not in the agreed form is the agent loop's decision, not this helper's."""
    text = str(text or "")
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            found = json.loads(text[start:end + 1])
            if isinstance(found, dict):
                return found
        except ValueError:
            pass
    return text
