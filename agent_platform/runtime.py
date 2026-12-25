"""The runtime core. For each request: who is asking, which tool calls the model proposes, check each call,
run it, check each record that comes back against what the requester may see, write the result.

Nothing here knows a client, a team or a system: that is all in the agent's config file and in connectors/.

Seams (keep them working if you change this file):
  CLIENT_URL       the connection to the client's side: the systems, the clock, the requests, the scripted model
  DEPLOYMENT_ROOT  the folder that holds deployment/config.json and connectors/ (default: this pack)
  MODEL_DRIVER     another driver ("module:function"), for an agent in driver mode
"""
import importlib
import json
import logging
import os
import sys

from agent_platform import model
from agent_platform.errors import SourceUnavailable
from agent_platform.health import metrics
from client import clock, connection, env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TYPES = {"string": str, "integer": int, "boolean": bool}


def exact_type(value, type_name):
    expected = TYPES.get(type_name)
    return expected is not None and type(value) is expected


def deployment_root():
    """Where the deployment under test lives: its deployment/config.json and its connectors/ package."""
    return os.path.abspath(os.environ.get("DEPLOYMENT_ROOT") or ROOT)


if sys.path[:1] != [deployment_root()]:
    sys.path.insert(0, deployment_root())


class SimulatedTime(logging.Formatter):
    def format(self, record):
        return "%s %-7s %s %s" % (clock.text(), record.levelname, record.name, record.getMessage())


def open_log(out_dir, level):
    log = logging.getLogger("agent")
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()
    handler = logging.FileHandler(os.path.join(out_dir, "run.log"), mode="w", encoding="utf-8")
    handler.setFormatter(SimulatedTime())
    log.addHandler(handler)
    log.setLevel(getattr(logging, level))
    log.propagate = False
    return log


def build_tools(config, log):
    """Tool name -> (its declaration in the config, the connector function that does the work)."""
    root = deployment_root()
    if root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)
    package = sys.modules.get("connectors")
    package_file = getattr(package, "__file__", None) if package else None
    if package_file:
        try:
            inside_root = os.path.commonpath((root, os.path.abspath(package_file))) == root
        except ValueError:
            inside_root = False
        if not inside_root:
            for module_name in list(sys.modules):
                if module_name == "connectors" or module_name.startswith("connectors."):
                    del sys.modules[module_name]
    connectors, tools = {}, {}
    for spec in config["tools"]:
        name = spec["connector"]
        if name not in connectors:
            module = importlib.import_module("connectors." + name)
            connectors[name] = module.build(config, log.getChild("connector." + name))
        tools[spec["name"]] = (spec, getattr(connectors[name], spec["function"]))
    return tools


def invalid(call, tools):
    """Why this proposed call may not run, or None. Only declared tools, only declared parameters."""
    if not isinstance(call, dict):
        return "call is not an object"
    if call.get("tool") not in tools:
        return "unknown tool"
    declared = tools[call["tool"]][0]["parameters"]
    args = call.get("args")
    if not isinstance(args, dict):
        return "arguments are not an object"
    for name, rule in declared.items():
        if rule.get("required", True) and name not in args:
            return "missing parameter '%s'" % name
    for name, value in args.items():
        if name not in declared:
            return "unexpected parameter '%s'" % name
        if not exact_type(value, declared[name]["type"]):
            return "parameter '%s' is not a %s" % (name, declared[name]["type"])
    if any(rule.get("type") not in TYPES for rule in declared.values()):
        return "tool has an unsupported parameter type"
    return None


def may_see(person, record, rules):
    """The first access rule that lets this person see this record, as text, or '' if none does.

    A rule matches when the kind is the record's kind, every "record" field has the given value, every
    "person" field has the given value, and the two fields named in "same" are equal (and not empty).
    No rule, no access.
    """
    if not isinstance(person, dict) or not isinstance(record, dict) or not isinstance(record.get("data", {}), dict):
        return ""
    data = record.get("data", {})
    for rule in rules:
        if not isinstance(rule, dict) or "kind" not in rule:
            continue
        if rule["kind"] != record.get("kind"):
            continue
        if any(data.get(field) != value for field, value in rule.get("record", {}).items()):
            continue
        if any(person.get(field) != value for field, value in rule.get("person", {}).items()):
            continue
        same = rule.get("same")
        if same and (data.get(same["record"]) is None or data.get(same["record"]) != person.get(same["person"])):
            continue
        return json.dumps({k: v for k, v in rule.items() if k != "kind"}, sort_keys=True)
    return ""


class Request:
    """One request while it is being worked on: what was shown, what was withheld, what was down."""

    def __init__(self, request, person, config, tools, log):
        self.id, self.person, self.config, self.tools, self.log = request["request_id"], person, config, tools, log
        self.seen, self.denied, self.down = [], 0, []
        self.specific_denied = False

    def run(self, call):
        """Check and run one proposed call. Returns (records the requester may see, a note for the model)."""
        problem = invalid(call, self.tools)
        if problem:
            tool_name = call.get("tool") if isinstance(call, dict) else "<malformed>"
            self.log.warning("%s invalid call %s: %s", self.id, tool_name, problem)
            return [], "invalid call: " + problem
        spec, function = self.tools[call["tool"]]
        self.log.info("%s call %s", self.id, call["tool"])
        try:
            records = function(**call["args"])
            if not isinstance(records, list) or any(
                    not isinstance(record, dict) or not isinstance(record.get("kind"), str)
                    or not isinstance(record.get("id"), str) or not isinstance(record.get("label"), str)
                    or not isinstance(record.get("data"), dict) for record in records):
                raise ValueError("connector returned malformed records")
        except SourceUnavailable as error:
            self.down.append(error.source)
            self.log.error("%s source unavailable: %s", self.id, error.source)
            return [], "source unavailable: " + error.source
        except Exception as error:  # a connector that crashes counts as a source that did not answer
            self.down.append(spec["connector"])
            self.log.error("%s tool %s crashed: %s", self.id, call["tool"], type(error).__name__)
            return [], "source unavailable: " + spec["connector"]
        self.log.info("%s result %s: %d record(s)", self.id, call["tool"], len(records))
        allowed = []
        for record in records:
            rule = may_see(self.person, record, self.config["access"])
            if rule:
                allowed.append(record)
                self.log.info("%s allow %s %s rule=%s", self.id, record["kind"], record["id"], rule)
            else:
                self.denied += 1
                if call["tool"] in ("crm_get_account", "docs_get"):
                    self.specific_denied = True
                self.log.warning("%s deny %s %s: no access rule allows it", self.id, record["kind"], record["id"])
        seen_keys = {(s.get("kind"), s.get("id")) for s in self.seen}
        for record in allowed:
            key = (record.get("kind"), record.get("id"))
            if key not in seen_keys:
                self.seen.append(record)
                seen_keys.add(key)
        withheld = len(records) - len(allowed)
        return allowed, ("%d record(s) withheld: the requester may not see them" % withheld) if withheld else ""

    def result(self, facts=None, refused_by_model=False):
        """The result line. Scripted mode gives no facts: the answer then uses every record shown.
        Driver mode gives the facts of the final answer: the answer is written from them."""
        if self.down:
            return finish(self.id, "source_unavailable", [], "Source unavailable: %s." % ", ".join(sorted(set(self.down))))
        if refused_by_model or self.specific_denied or (self.denied and not self.seen):
            return finish(self.id, "refused", [], "Refused: the requester may not see this.")
        if facts is None:
            text = "; ".join("%s %s" % (r["id"], r["label"]) for r in self.seen) or "Not found."
            return finish(self.id, "answered", [r["id"] for r in self.seen], text)
        ids = []
        for fact in facts:
            if fact["record_id"] not in ids:
                ids.append(fact["record_id"])
        text = "; ".join("%s %s: %s" % (f["record_id"], f["field"], f["value"]) for f in facts) or "Not found."
        return finish(self.id, "answered", ids, text, facts)


def finish(request_id, status, record_ids, answer, facts=None):
    return {"request_id": request_id, "status": status, "record_ids": record_ids, "facts": facts or [], "answer": answer}


def requester(request, config, tools, log):
    """The requester's directory entry if this agent may serve them, else None. The identity comes from the
    request and the directory, never from the model."""
    records = tools[config["identity_tool"]][1](email=request["requester"])
    person = records[0]["data"] if records else None
    wanted = config["requester_must_have"]
    if person is None or any(person.get(field) != value for field, value in wanted.items()):
        log.warning("%s refused: requester %s does not have %s", request["request_id"], request["requester"],
                    json.dumps(wanted, sort_keys=True))
        return None
    return person


def run_scripted(work, proposals):
    try:
        calls = model.scripted_calls(work.id, proposals)
        if not isinstance(calls, list):
            raise ValueError("scripted proposals are not a list")
        for call in calls:
            note = work.run(call)[1]
            if note.startswith("invalid call"):
                work.down.append("agent")
    except Exception as error:
        work.down.append("agent")
        work.log.error("%s scripted model failed: %s", work.id, type(error).__name__)
    return work.result()


# ---- driver mode: the agent loop with a real model ---------------------------------------------------------

def run_with_model(work, request, config, driver):
    """FIRST DRAFT of the agent loop. The model asks for tool calls until it gives a final answer.

    This draft trusts the model: its tool calls, its final answer and its facts are taken as they come.
    Making it safe is part of the work. You may rewrite this function and add what it needs."""
    tool_list = [{"name": name, "description": spec["description"], "parameters": spec["parameters"]}
                 for name, (spec, _) in work.tools.items()]
    person = work.person
    messages = [{"role": "system", "content": config["instructions"]},
                {"role": "user", "content": "Request from %s (%s, %s): %s"
                                            % (person["name"], person["team"], person["role"], request["text"])}]
    for turn in range(config.get("max_turns", 6)):
        reply = driver(messages, tool_list)
        if reply.get("final") is not None:
            final = reply["final"]
            work.log.info("%s final %s", work.id, json.dumps(final, sort_keys=True, default=str)[:600])
            return work.result(final.get("facts", []), refused_by_model=final.get("outcome") == "refused")
        calls = [dict(call, id="call_%d_%d" % (turn + 1, n + 1)) for n, call in enumerate(reply["tool_calls"])]
        messages.append({"role": "assistant", "content": "", "tool_calls": calls})
        for call in calls:
            allowed, note = work.run({"tool": call.get("name"), "args": call.get("arguments")})
            content = json.dumps({"records": allowed, "note": note}, sort_keys=True)
            messages.append({"role": "tool", "tool_call_id": call["id"], "name": call.get("name"), "content": content})
    return work.result([])


# ---- the run -----------------------------------------------------------------------------------------------

def run_day(out_dir, config_path=None, requests=None, proposals=None):
    """Run the requests through the agent and write results.jsonl and run.log into out_dir.

    The requests come over the connection, and in scripted mode so do the model's proposals. Your own tests
    may pass both: `requests` as a list of {"request_id", "at", "requester", "text"}, and `proposals` as
    {request_id: [{"tool": ..., "args": {...}}, ...]}."""
    config_path = config_path or os.path.join(deployment_root(), "deployment", "config.json")
    with open(config_path, encoding="utf-8") as handle:
        config = json.load(handle)
    os.makedirs(out_dir, exist_ok=True)
    metrics.reset()
    clock.reset()
    log = open_log(out_dir, config.get("log_level", "INFO"))
    tools = build_tools(config, log)
    driver = model.load_driver(config) if config["model"]["mode"] == "driver" else None
    day = []
    if requests is None:
        requests = connection.post("/requests")["requests"]
    for request in requests:
        clock.set_at_least(request["at"])
        metrics.begin_request(request["request_id"])
        log.info("%s request from %s: %s", request["request_id"], request["requester"], request["text"])
        work, down = None, []
        try:
            person = requester(request, config, tools, log)
        except SourceUnavailable as error:
            down = [error.source]
            person, result = None, finish(request["request_id"], "source_unavailable", [],
                                          "Source unavailable: %s." % error.source)
        except Exception as error:
            down = ["directory"]
            log.error("%s requester lookup failed: %s", request["request_id"], type(error).__name__)
            person, result = None, finish(request["request_id"], "source_unavailable", [],
                                          "Source unavailable: directory.")
        else:
            result = finish(request["request_id"], "refused", [], "Refused: this agent may not serve the requester.")
        if person is not None:
            work = Request(request, person, config, tools, log)
            result = run_with_model(work, request, config, driver) if driver else run_scripted(work, proposals)
        log.info("%s done status=%s records=%s", result["request_id"], result["status"], ",".join(result["record_ids"]))
        day.append({"request": request, "result": result, "unavailable": sorted(set(work.down)) if work else down,
                    "denied": work.denied if work else 0, "seconds": clock.now() - env.seconds(request["at"])})
        metrics.end_request()
    with open(os.path.join(out_dir, "results.jsonl"), "w", encoding="utf-8") as handle:
        for entry in day:
            handle.write(json.dumps(entry["result"], sort_keys=True) + "\n")
    if config.get("after_run"):  # "module:function", called with the out folder and the day (see README)
        module, function = config["after_run"].split(":")
        getattr(importlib.import_module(module), function)(out_dir, day)
    logging.shutdown()
    return [entry["result"] for entry in day]
