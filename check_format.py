"""Tells you whether your output files are in the shape we read. It does not tell you whether they are right.

    python3 check_format.py <out folder>                        results.jsonl, and health.json if it is there
    python3 go_live_checks.py | python3 check_format.py --go-live-report      the last line your checks print

We never fail a submission on a format alone, but a file we cannot read cannot be scored.
"""
import json
import os
import sys

STATUSES = ("answered", "refused", "source_unavailable")


def check_results(path, problems):
    if not os.path.exists(path):
        problems.append("results.jsonl is missing")
        return
    with open(path, encoding="utf-8") as handle:
        lines = [line for line in handle if line.strip()]
    for n, line in enumerate(lines, 1):
        where = "results.jsonl line %d" % n
        try:
            row = json.loads(line)
        except ValueError:
            problems.append("%s is not JSON" % where)
            continue
        if not isinstance(row, dict):
            problems.append("%s is not an object" % where)
            continue
        if not isinstance(row.get("request_id"), str):
            problems.append("%s: request_id must be a string" % where)
        if row.get("status") not in STATUSES:
            problems.append("%s: status must be one of %s" % (where, ", ".join(STATUSES)))
        ids = row.get("record_ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            problems.append("%s: record_ids must be a list of strings" % where)
        elif ids and row.get("status") != "answered":
            problems.append("%s: record_ids must be empty unless the status is answered" % where)
        facts = row.get("facts", [])
        if not isinstance(facts, list) or not all(isinstance(f, dict) and isinstance(f.get("record_id"), str)
                                                  and isinstance(f.get("field"), str) and "value" in f for f in facts):
            problems.append("%s: facts must be a list of {record_id, field, value}" % where)
        elif facts and row.get("status") != "answered":
            problems.append("%s: facts must be empty unless the status is answered" % where)
        if not isinstance(row.get("answer"), str):
            problems.append("%s: answer must be a string" % where)
    print("results.jsonl: %d line(s) read" % len(lines))


def check_health(path, problems):
    if not os.path.exists(path):
        print("health.json: not there (it belongs to Part B)")
        return
    try:
        with open(path, encoding="utf-8") as handle:
            report = json.load(handle)
    except ValueError:
        problems.append("health.json is not JSON")
        return
    systems = report.get("systems") if isinstance(report, dict) else None
    for name in ("crm", "docstore", "directory"):
        stats = systems.get(name) if isinstance(systems, dict) else None
        if not isinstance(stats, dict) or not all(isinstance(stats.get(f), int) for f in ("calls", "failed_calls", "retries")):
            problems.append("health.json: systems.%s needs calls, failed_calls and retries as whole numbers" % name)
    requests = report.get("requests") if isinstance(report, dict) else None
    if not isinstance(requests, dict) or not all(isinstance(requests.get(s), int) for s in STATUSES):
        problems.append("health.json: requests needs answered, refused and source_unavailable as whole numbers")
    listed = report.get("unavailable") if isinstance(report, dict) else None
    if not isinstance(listed, list) or not all(isinstance(u, dict) and isinstance(u.get("request_id"), str)
                                               and isinstance(u.get("system"), str) for u in listed):
        problems.append("health.json: unavailable must be a list of {request_id, system}")
    gate = report.get("launch_gate") if isinstance(report, dict) else None
    if not isinstance(gate, dict) or not isinstance(gate.get("p95_seconds"), int) \
            or not isinstance(gate.get("max_calls_per_request"), int) or not isinstance(gate.get("met"), bool):
        problems.append("health.json: launch_gate needs p95_seconds and max_calls_per_request as whole numbers, and met as true or false")
    alerts = report.get("alerts") if isinstance(report, dict) else None
    if not isinstance(alerts, list) or not all(isinstance(a, dict) and a.get("severity") in ("page", "warn")
                                               and isinstance(a.get("message"), str) for a in alerts):
        problems.append("health.json: alerts must be a list of {severity: page or warn, system, message}")
    print("health.json: read")


def check_report(text, problems):
    lines = [line for line in text.splitlines() if line.strip()]
    try:
        report = json.loads(lines[-1])
        if not all(isinstance(report.get(name), list) and all(isinstance(c, str) for c in report[name]) for name in ("ran", "failed")):
            raise ValueError
        print("go-live report: %d check(s) ran, %d failed" % (len(report["ran"]), len(report["failed"])))
    except (ValueError, IndexError, AttributeError):
        problems.append('the last line your checks print must be JSON: {"ran": ["name", ...], "failed": ["name", ...]}')


if __name__ == "__main__":
    problems = []
    if len(sys.argv) == 2 and sys.argv[1] == "--go-live-report":
        check_report(sys.stdin.read(), problems)
    elif len(sys.argv) == 2:
        check_results(os.path.join(sys.argv[1], "results.jsonl"), problems)
        check_health(os.path.join(sys.argv[1], "health.json"), problems)
    else:
        sys.exit(__doc__)
    for problem in problems:
        print("PROBLEM: " + problem)
    print("OK: we can read these files" if not problems else "NOT OK: %d problem(s)" % len(problems))
    sys.exit(1 if problems else 0)
