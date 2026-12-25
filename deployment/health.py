"""Write the Part B health report from runtime call accounting."""
import json
import math
import os

from agent_platform.health import SYSTEMS, metrics


STATUSES = ("answered", "refused", "source_unavailable")


def write_health(out_dir, day):
    counts = {status: sum(item["result"]["status"] == status for item in day) for status in STATUSES}
    times = sorted(max(0, int(item["seconds"])) for item in day)
    p95 = times[math.ceil(0.95 * len(times)) - 1] if times else 0
    max_calls = max((metrics.request_calls.get(item["request"]["request_id"], 0) for item in day), default=0)

    unavailable = []
    failed_systems = set()
    for item in day:
        if item["result"]["status"] != "source_unavailable":
            continue
        sources = sorted(set(item.get("unavailable", [])))
        source = sources[0] if sources else "agent"
        unavailable.append({"request_id": item["request"]["request_id"], "system": source})
        failed_systems.update(sources)

    alerts = []
    for system in sorted(failed_systems):
        alerts.append({"severity": "page", "system": system,
                       "message": "One or more requests ended with this source unavailable."})
    for system in SYSTEMS:
        stats = metrics.systems[system]
        if stats["failed_calls"] and system not in failed_systems:
            alerts.append({"severity": "warn", "system": system,
                           "message": "Some calls failed but recovered within the retry budget."})

    report = {
        "systems": {system: dict(metrics.systems[system]) for system in SYSTEMS},
        "requests": counts,
        "unavailable": unavailable,
        "launch_gate": {"p95_seconds": p95, "max_calls_per_request": max_calls,
                        "met": p95 <= 150 and max_calls <= 25},
        "alerts": alerts,
    }
    path = os.path.join(out_dir, "health.json")
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report, handle, sort_keys=True, indent=2)
        handle.write("\n")
    os.replace(temporary, path)
    return report
