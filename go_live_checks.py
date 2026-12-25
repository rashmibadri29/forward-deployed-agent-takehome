"""Sandbox-backed deployment checks. Run with: python3 go_live_checks.py"""
import json
import logging
import os
import tempfile

from agent_platform import runtime
from agent_platform.health import metrics
from client import clock, connection, env, sandbox
from deployment.health import write_health


def load_config():
    path = os.path.join(runtime.deployment_root(), "deployment", "config.json")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def temp_run(config, request, proposals):
    with tempfile.TemporaryDirectory(prefix="agent-go-live-") as out_dir:
        results = runtime.run_day(out_dir, requests=[request], proposals=proposals)
        with open(os.path.join(out_dir, "health.json"), encoding="utf-8") as handle:
            report = json.load(handle)
        return results[0], report


def compare_call_counts(report):
    rows = sandbox.calls()
    for system in ("crm", "docstore", "directory"):
        actual = [row for row in rows if row.get("system") == system]
        stats = report["systems"][system]
        if stats["calls"] != len(actual):
            return False, "%s calls reported %d, sandbox recorded %d" % (system, stats["calls"], len(actual))
        failed = sum(row.get("status") not in (200, 404) for row in actual)
        if stats["failed_calls"] != failed:
            return False, "%s failed_calls reported %d, sandbox recorded %d" % (system, stats["failed_calls"], failed)
        last_status, retries = {}, 0
        for row in actual:
            signature = (row.get("call"), json.dumps(row.get("args", {}), sort_keys=True))
            if signature in last_status and last_status[signature] not in (200, 404):
                retries += 1
            last_status[signature] = row.get("status")
        if stats["retries"] != retries:
            return False, "%s retries reported %d, sandbox call sequence indicates %d" % (
                system, stats["retries"], retries)
    return True, ""


def run_checks():
    ran, failed = [], []

    def check(name, fn):
        ran.append(name)
        try:
            ok, detail = fn()
        except Exception as error:
            ok, detail = False, type(error).__name__
        if not ok:
            failed.append(name)
            print("FAIL %s: %s" % (name, detail))

    if not os.environ.get("CLIENT_URL"):
        connection.start_local("day")

    config = load_config()
    log = logging.getLogger("go-live-checks")

    def config_tools():
        tools = runtime.build_tools(config, log)
        if config.get("identity_tool") not in tools:
            return False, "configured identity tool is missing"
        if not tools or any(not callable(function) for _, function in tools.values()):
            return False, "one or more configured connector functions are unavailable"
        return True, ""

    check("config_and_connector_tools", config_tools)

    def access_rules():
        data = sandbox.data()
        people = [p for p in data["directory"] if p.get("active")]
        if not people:
            return False, "sandbox has no active staff to check"
        person = people[0]
        employee = dict(person, role="employee")
        other_team = next((p.get("team") for p in people if p.get("team") != person.get("team")), "__other_team__")
        def rec(kind, data):
            return {"kind": kind, "id": "check", "label": "check", "data": data}
        cases = [
            ("same_owner_other_office", rec("crm_account", {"owner_team": person["team"], "office": "__other_office__"}), True),
            ("other_owner_same_office", rec("crm_account", {"owner_team": other_team, "office": person.get("office")}), False),
            ("same_team_contact", rec("crm_contact", {"owner_team": person["team"]}), True),
            ("other_team_note", rec("crm_note", {"owner_team": other_team}), False),
            ("internal_document", rec("document", {"classification": "internal", "team": other_team}), True),
            ("other_team_document", rec("document", {"classification": "team", "team": other_team}), False),
            ("restricted_employee", rec("document", {"classification": "restricted", "team": person["team"]}), False),
        ]
        for name, record, expected in cases:
            requester = employee if name == "restricted_employee" else person
            if bool(runtime.may_see(requester, record, config["access"])) != expected:
                return False, "access case failed: " + name
        lead = dict(person, role="lead")
        restricted = rec("document", {"classification": "restricted", "team": person["team"]})
        if not runtime.may_see(lead, restricted, config["access"]):
            return False, "restricted team lead should have access"
        return True, ""

    check("access_policy_invariants", access_rules)

    def pagination():
        data = sandbox.data()
        accounts = data["crm"]["accounts"]
        if not accounts:
            return False, "sandbox has no accounts"
        team = max({a["owner_team"] for a in accounts}, key=lambda t: sum(a["owner_team"] == t for a in accounts))
        expected = {a["account_id"] for a in accounts if a["owner_team"] == team}
        sandbox.reset({"page_size": 2, "token_lifetime_seconds": 60,
                       "rate_limit": {"calls": 100, "window_seconds": 60}}, [])
        tools = runtime.build_tools(config, log)
        records = tools["crm_list_accounts"][1](owner_team=team)
        got = {r["id"] for r in records}
        return (got == expected and len(records) == len(expected),
                "expected %d distinct accounts, got %d" % (len(expected), len(records)))

    def transient_retry_and_metrics():
        sandbox.reset()
        data = sandbox.data()
        person = next(p for p in data["directory"] if p.get("active"))
        request = {"request_id": "GL-RETRY", "at": "09:00", "requester": person["email"],
                   "text": "Find onboarding documents"}
        proposals = {request["request_id"]: [{"tool": "docs_search", "args": {"text": "onboarding"}}]}
        result, report = temp_run(config, request, proposals)
        rows = [r for r in sandbox.calls() if r.get("system") == "docstore" and r.get("call") == "search"]
        count_ok, detail = compare_call_counts(report)
        if result["status"] != "answered" or [r.get("status") for r in rows] != [504, 200]:
            return False, "transient docstore retry did not recover: %s" % [r.get("status") for r in rows]
        if report["systems"]["docstore"]["retries"] != 1:
            return False, "docstore retry count should be 1"
        if not any(a.get("severity") == "warn" and a.get("system") == "docstore" for a in report["alerts"]):
            return False, "health report omitted a warning for the recovered docstore failure"
        if not count_ok:
            return False, detail
        return True, ""

    def not_found_is_success_and_health_is_truthful():
        sandbox.reset(None, [{"system": "directory", "from": "09:02", "to": "12:00"}])
        data = sandbox.data()
        active = next(p for p in data["directory"] if p.get("active"))
        inactive = next((p for p in data["directory"] if not p.get("active")), None)
        if inactive is None:
            return False, "sandbox has no inactive staff for refusal coverage"
        requests = [
            {"request_id": "GL-404", "at": "09:00", "requester": active["email"], "text": "Get missing document"},
            {"request_id": "GL-REFUSED", "at": "09:01", "requester": inactive["email"], "text": "List accounts"},
            {"request_id": "GL-DIRECTORY-DOWN", "at": "09:02", "requester": "offline-check@example.invalid", "text": "List accounts"},
        ]
        proposals = {"GL-404": [{"tool": "docs_get", "args": {"doc_id": "__missing_document__"}}]}
        with tempfile.TemporaryDirectory(prefix="agent-go-live-health-") as out_dir:
            results = runtime.run_day(out_dir, requests=requests, proposals=proposals)
            with open(os.path.join(out_dir, "health.json"), encoding="utf-8") as handle:
                report = json.load(handle)
        if [r["status"] for r in results] != ["answered", "refused", "source_unavailable"]:
            return False, "expected answered/refused/source_unavailable, got %s" % [r["status"] for r in results]
        doc = report["systems"]["docstore"]
        if doc != {"calls": 1, "failed_calls": 0, "retries": 0}:
            return False, "404 should count as a successful single call: %s" % doc
        if report["requests"] != {"answered": 1, "refused": 1, "source_unavailable": 1}:
            return False, "health request totals are inaccurate: %s" % report["requests"]
        if len(report["unavailable"]) != 1 or report["unavailable"][0] != {
                "request_id": "GL-DIRECTORY-DOWN", "system": "directory"}:
            return False, "health report did not list exactly the unavailable directory request"
        if not any(a.get("severity") == "page" and a.get("system") == "directory" for a in report["alerts"]):
            return False, "health report omitted page alert for unavailable directory"
        ok, detail = compare_call_counts(report)
        return ok, detail

    def token_renewal():
        data = sandbox.data()
        person = next(p for p in data["directory"] if p.get("active"))
        sandbox.reset({"page_size": 2, "token_lifetime_seconds": 2,
                       "rate_limit": {"calls": 100, "window_seconds": 60}}, [])
        request = {"request_id": "GL-RENEW", "at": "09:00", "requester": person["email"],
                   "text": "List the accounts for my team"}
        proposals = {request["request_id"]: [{"tool": "crm_list_accounts", "args": {"owner_team": person["team"]}}]}
        result, report = temp_run(config, request, proposals)
        auth = [r for r in sandbox.calls() if r.get("system") == "crm" and r.get("call") in ("token", "refresh")]
        if result["status"] != "answered" or not any(r.get("call") == "refresh" for r in auth):
            return False, "short token did not renew successfully"
        count_ok, detail = compare_call_counts(report)
        return count_ok, detail

    def renewal_after_401_is_counted_as_retry():
        sandbox.reset({"page_size": 2, "token_lifetime_seconds": 60,
                       "rate_limit": {"calls": 100, "window_seconds": 60}}, [])
        data = sandbox.data()
        accounts = data["crm"]["accounts"]
        if not accounts:
            return False, "sandbox has no CRM account for the renewal check"
        request = {"request_id": "GL-401-RENEW", "at": "09:00", "requester": "renewal-check@example.invalid",
                   "text": "Get an account"}
        metrics.reset()
        clock.reset()
        metrics.begin_request(request["request_id"])
        tools = runtime.build_tools(config, log)
        get_account = tools["crm_get_account"][1]
        connector = get_account.__self__
        connector._sign_in()
        connector.token = "expired-check-token"
        connector.expires_at = clock.now() + 100
        records = get_account(account_id=accounts[0]["account_id"])
        metrics.end_request()
        if not records:
            return False, "CRM request did not recover after the 401 and token refresh"
        rows = [r for r in sandbox.calls() if r.get("system") == "crm"]
        statuses = [(r.get("call"), r.get("status")) for r in rows]
        expected = [("token", 200), ("get_account", 401), ("refresh", 200), ("get_account", 200)]
        if statuses != expected:
            return False, "expected sign-in, 401, refresh, repeated call; got %s" % statuses
        day = [{"request": request, "result": {"status": "answered"}, "unavailable": [], "denied": 0,
                "seconds": clock.now() - env.seconds(request["at"])}]
        with tempfile.TemporaryDirectory(prefix="agent-go-live-401-") as out_dir:
            report = write_health(out_dir, day)
        crm_stats = report["systems"]["crm"]
        if crm_stats != {"calls": 4, "failed_calls": 1, "retries": 1}:
            return False, "401/refresh metrics were inaccurate: %s" % crm_stats
        return compare_call_counts(report)

    def persistent_failure():
        sandbox.reset(None, [{"system": "docstore", "from": "09:00", "to": "12:00", "retry_after": 60}])
        data = sandbox.data()
        person = next(p for p in data["directory"] if p.get("active"))
        request = {"request_id": "GL-DOWN", "at": "09:00", "requester": person["email"],
                   "text": "Open a document"}
        proposals = {request["request_id"]: [{"tool": "docs_get", "args": {"doc_id": data["documents"][0]["doc_id"]}}]}
        result, report = temp_run(config, request, proposals)
        rows = [r for r in sandbox.calls() if r.get("system") == "docstore"]
        if result["status"] != "source_unavailable" or result["record_ids"]:
            return False, "persistent outage became %s with ids %s" % (result["status"], result["record_ids"])
        if len(rows) > config["retry"]["max_attempts"] or len(rows) != 2:
            return False, "retry_after beyond remaining wait budget should stop after two calls"
        if report["systems"]["docstore"]["retries"] != 1:
            return False, "docstore retry count should be 1"
        if len(report["unavailable"]) != 1 or report["unavailable"][0]["system"] != "docstore":
            return False, "health report omitted unavailable docstore request"
        if not any(a["severity"] == "page" and a.get("system") == "docstore" for a in report["alerts"]):
            return False, "health report omitted docstore page alert"
        if report["launch_gate"]["p95_seconds"] > config["retry"]["max_wait_seconds"] + 10:
            return False, "request duration suggests retry wait exceeded its configured budget"
        expected_gate = report["launch_gate"]["p95_seconds"] <= 150 \
            and report["launch_gate"]["max_calls_per_request"] <= 25
        if report["launch_gate"]["met"] != expected_gate:
            return False, "launch gate disagrees with reported thresholds"
        count_ok, detail = compare_call_counts(report)
        return count_ok, detail

    check("pagination_completeness", pagination)
    check("transient_retry_and_metrics", transient_retry_and_metrics)
    check("404_refusal_unavailability_and_health_totals", not_found_is_success_and_health_is_truthful)
    check("crm_token_renewal", token_renewal)
    check("401_renewal_retry_accounting", renewal_after_401_is_counted_as_retry)
    check("persistent_failure_health_and_gate", persistent_failure)

    sandbox.reset()
    print(json.dumps({"ran": ran, "failed": failed}, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run_checks())
