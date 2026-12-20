"""Bounded read-only snapshots. Missing measurements stay unknown."""

import json
import math
import time
from datetime import datetime
from http.client import HTTPConnection
from urllib.parse import urlencode

from previews.__main__ import LOCAL, kube
from previews.model import allocation

from . import cluster


def read(port, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("GET", path)
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError("Local data source unavailable")
        return json.loads(res.read(2_000_000))
    finally:
        conn.close()


def metrics():
    end = int(time.time())
    query = '{__name__=~"checkout:(requests_per_second|error_ratio_30m|budget_remaining|targets_up)"}'
    params = urlencode({"query": query, "start": end-1800, "end": end, "step": 10})
    raw = read(3300, "/api/datasources/proxy/uid/cloudpilot/api/v1/query_range?" + params)
    result = {}
    for row in raw["data"]["result"]:
        values = [[t, float(n)] for t, n in row["values"] if math.isfinite(float(n))]
        result[row["metric"]["__name__"].split(":")[1]] = values
    return result


def incidents():
    logs = kube("-n", "cloudpilot-monitoring", "logs", "deployment/monitoring",
                "-c", "receiver", "--tail=60", timeout=8)
    events = []
    for line in logs.splitlines():
        try:
            row = json.loads(line)
            events.append({k: row[k] for k in ("timestamp", "status", "alert", "severity")})
        except (ValueError, KeyError, TypeError):
            continue
    return events[::-1]


def reports():
    rows = []
    for file in sorted((LOCAL / "reliability").glob("cloudpilot-sre-*.json"),
                       key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
        try:
            item = json.loads(file.read_text(encoding="utf-8"))
            rows.append({k: item.get(k) for k in ("namespace", "started", "requests", "errors",
                         "p95_ms", "recovery_seconds", "replacement_quotes", "checks", "passed",
                         "cleanup", "objectives", "timeline", "success_percent")})
        except (OSError, ValueError, AttributeError):
            continue
    return rows


def live():
    obj = json.loads(kube("-n", "cloudpilot", "get", "rollout", "checkout", "-o", "json", timeout=8))
    meta, status = obj["metadata"], obj["status"]
    return {"name": "cloudpilot", "namespace": "cloudpilot", "protected": True,
            "created": datetime.fromisoformat(meta["creationTimestamp"]).timestamp(),
            "status": status.get("phase", "Unknown"), "ready": status.get("readyReplicas", 0),
            "spec": {"replicas": obj["spec"]["replicas"],
                     "version": meta.get("annotations", {}).get("cloudpilot.dev/source", "GitOps")[:8]}}


def snapshot(records):
    warnings = []
    result = {"connected": False, "metrics": {}, "incidents": [], "warnings": warnings,
              "environments": [], "reports": reports(), "updated": time.time()}
    try:
        cluster.local_only()
        result["connected"] = True
    except Exception:
        warnings.append("Kind is unavailable. Check Docker and the CloudPilot kubeconfig.")
    if result["connected"]:
        for key, reader in [("Live checkout", live), ("Alert history", incidents),
                            ("Grafana metrics", metrics)]:
            try:
                data = reader()
                if reader is live:
                    result["environments"].append(data)
                else:
                    result["incidents" if reader is incidents else "metrics"] = data
            except Exception:
                warnings.append(key + " unavailable.")
    for record in records:
        row = {**record, "namespace": cluster.namespace(record["name"]), "status": "Unknown"}
        if result["connected"]:
            try:
                cluster.owned(record)
                dep = cluster.deployment(record)
                row["ready"] = dep["status"].get("readyReplicas", 0)
                spec = record["spec"]
                matches = (dep["spec"]["template"]["spec"]["containers"][0]["image"]
                           == cluster.IMAGES[spec["version"]])
                row["status"] = ("Healthy" if matches and record["verified"] and
                                 row["ready"] == spec["replicas"] else "Check rollout")
            except Exception:
                row["status"] = "Unavailable"
        result["environments"].append(row)
    if result["connected"]:
        try:
            raw = read(19003, "/allocation/compute?window=1h&aggregate=namespace&resolution=1m&accumulate=true")
            for row in result["environments"]:
                row["cost"] = allocation(raw, row["namespace"])
        except Exception:
            warnings.append("OpenCost unavailable.")
    return result
