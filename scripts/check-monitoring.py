"""Run via monitoring.ps1 inside the receiver container, using only loopback."""

import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


def get(path):
    with urlopen("http://127.0.0.1:" + path, timeout=5) as response:
        return json.load(response)


def wait_for(description, check, timeout=75):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            print(description)
            return
        time.sleep(2)
    raise TimeoutError(description)


def query(expr):
    result = get("3000/api/datasources/proxy/uid/cloudpilot/api/v1/query?"
                 + urlencode({"query": expr}))
    return result["data"]["result"]


def healthy():
    metrics = {}
    for name in ("targets_up", "requests_per_second", "error_ratio"):
        values = query("checkout:" + name)
        if not values:
            return False
        metrics[name] = float(values[0]["value"][1])
    print(metrics)
    return (metrics["targets_up"] >= 4 and metrics["requests_per_second"] > 0
            and metrics["error_ratio"] <= 0.05)


def active():
    return any(a["labels"]["alertname"] == "CloudPilotDrill"
               for a in get("9093/api/v2/alerts"))


def drill():
    marker = Path("/scratch/drill")
    if active():
        raise RuntimeError("Previous drill still active")
    start = time.time()

    def received(status):
        return any(e["timestamp"] >= start and e["alert"] == "CloudPilotDrill"
                   and e["status"] == status for e in get("9080/incidents"))

    # A terminated client may leave a marker after the probe has self-healed.
    if marker.exists() and start - marker.stat().st_mtime >= 120:
        marker.unlink(missing_ok=True)
    marker.touch(exist_ok=False)
    try:
        wait_for("Alertmanager firing and webhook received",
                 lambda: active() and received("firing"))
    finally:
        marker.unlink(missing_ok=True)
    wait_for("Alertmanager clear and resolution received",
             lambda: not active() and received("resolved"))


board = get("3000/api/dashboards/uid/cloudpilot-checkout")["dashboard"]
if len(board["panels"]) != 12:
    raise RuntimeError("Expected twelve provisioned panels")
for panel in board["panels"]:
    for target in panel["targets"]:
        query(target["expr"])
print("All dashboard queries accepted through Grafana")
wait_for("Checkout healthy", healthy)
for name in ("requests_30m", "error_ratio_30m", "budget_remaining", "burn_rate_5m"):
    values = query("checkout:" + name)
    if not values:
        raise RuntimeError("Missing SLO data for " + name)
    print(name, float(values[0]["value"][1]))
if sys.argv[1] == "Drill":
    drill()
    wait_for("Checkout healthy after recovery", healthy)
print("Current Alertmanager alerts:", [a["labels"]["alertname"] for a in get("9093/api/v2/alerts")])
