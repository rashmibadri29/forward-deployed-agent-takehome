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
        self.successful_data_calls = 0
        self.specific_denied = False

    def run(self, call):
        """Check and run one proposed call. Returns (records the requester may see, a note for the model)."""
        problem = invalid(call, self.tools)
        if problem:
            self.log.warning("%s invalid model tool call: %s", self.id, problem)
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
        if call["tool"] != self.config.get("identity_tool"):
            self.successful_data_calls += 1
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
    if not requester_eligible(person, wanted):
        log.warning("%s refused: requester %s does not have %s", request["request_id"], request["requester"],
                    json.dumps(wanted, sort_keys=True))
        return None
    return person


def requester_eligible(person, required):
    """Whether a directory identity matches every configured requester requirement."""
    return isinstance(person, dict) and isinstance(required, dict) \
        and all(person.get(field) == value for field, value in required.items())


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
    """Run a model loop and accept only facts copied exactly from records shown in this request."""
    tool_list = [{"name": name, "description": spec["description"], "parameters": spec["parameters"]}
                 for name, (spec, _) in work.tools.items()]
    person = work.person
    messages = [{"role": "system", "content": config["instructions"]},
                {"role": "user", "content": "Request from %s (%s, %s): %s"
                                            % (person["name"], person["team"], person["role"], request["text"])}]

    def failed(source="model"):
        work.down.append(source)
        return work.result()

    for turn in range(config.get("max_turns", 6)):
        try:
            reply = driver(messages, tool_list)
        except Exception as error:
            work.log.error("%s model call failed: %s", work.id, type(error).__name__)
            return failed()
        if not isinstance(reply, dict) or len(reply) != 1:
            work.log.error("%s model returned malformed reply", work.id)
            return failed()
        if "final" in reply:
            final = reply["final"]
            if not isinstance(final, dict) or set(final) != {"outcome", "facts"}:
                work.log.error("%s model returned malformed final answer", work.id)
                return failed()
            outcome, facts = final["outcome"], final["facts"]
            if outcome not in ("found", "not_found", "refused") or not isinstance(facts, list):
                work.log.error("%s model returned invalid outcome or facts", work.id)
                return failed()
            if outcome == "found" and not facts and (work.specific_denied or (work.denied and not work.seen)):
                return work.result()
            # An empty answer is meaningful only after a source has actually been queried.
            # Otherwise a model can silently skip a failed/needed source and claim "not found".
            if outcome == "not_found" and work.successful_data_calls == 0:
                work.log.error("%s model returned not_found without a successful source lookup", work.id)
                return failed("agent")
            if (outcome == "found") != bool(facts):
                work.log.error("%s model returned inconsistent outcome and facts", work.id)
                return failed()
            if outcome in ("not_found", "refused"):
                return work.result([], refused_by_model=(outcome == "refused"))

            records = {record["id"]: record["data"] for record in work.seen}
            verified, unique = [], set()
            for fact in facts:
                if not isinstance(fact, dict) or set(fact) != {"record_id", "field", "value"}:
                    return failed()
                record_id, field, value = fact["record_id"], fact["field"], fact["value"]
                if not isinstance(record_id, str) or not isinstance(field, str) or record_id not in records:
                    return failed()
                data = records[record_id]
                if field not in data or type(value) is not type(data[field]) or value != data[field]:
                    return failed()
                key = (record_id, field)
                if key in unique:
                    return failed()
                unique.add(key)
                verified.append({"record_id": record_id, "field": field, "value": value})
            work.log.info("%s model final accepted with %d verified fact(s)", work.id, len(verified))
            return work.result(verified)
        if "tool_calls" not in reply or not isinstance(reply["tool_calls"], list) or not reply["tool_calls"]:
            work.log.error("%s model returned malformed tool calls", work.id)
            return failed()
        calls = []
        for n, call in enumerate(reply["tool_calls"]):
            if not isinstance(call, dict) or set(call) != {"name", "arguments"} \
                    or not isinstance(call["name"], str) or not isinstance(call["arguments"], dict):
                work.log.error("%s model returned malformed tool call", work.id)
                return failed()
            calls.append({"id": "call_%d_%d" % (turn + 1, n + 1),
                          "name": call["name"], "arguments": call["arguments"]})
        messages.append({"role": "assistant", "content": "", "tool_calls": calls})
        for call in calls:
            allowed, note = work.run({"tool": call.get("name"), "args": call.get("arguments")})
            if note.startswith("invalid call:"):
                return failed("agent")
            if work.down:
                return work.result()
            content = json.dumps({"records": allowed, "note": note}, sort_keys=True)
            messages.append({"role": "tool", "tool_call_id": call["id"], "name": call.get("name"), "content": content})
    work.log.error("%s model exceeded the turn limit", work.id)
    return failed()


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
        log.info("%s request received (text_length=%d)", request["request_id"], len(request["text"]))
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
            try:
                result = run_with_model(work, request, config, driver) if driver else run_scripted(work, proposals)
            except Exception as error:
                source = "model" if driver else "agent"
                work.down.append(source)
                log.error("%s request execution failed: %s", request["request_id"], type(error).__name__)
                result = work.result()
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
