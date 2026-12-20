"""Bound the fault to one disposable Deployment and evaluate observed recovery."""

import json
import math
import re
from pathlib import Path

import yaml

from gitops.policy import validate

K6 = "docker.io/grafana/k6@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276"
LABEL = "cloudpilot.dev/experiment"
TARGET = 0.995
P95_MS = 250
RECOVERY_SECONDS = 30
HERE = Path(__file__).resolve().parent


def namespace(run):
    if not re.fullmatch("[a-f0-9]{12}", run):
        raise ValueError("Invalid run ID")
    return "cloudpilot-sre-" + run


def resources(run):
    ns = namespace(run)
    labels = {LABEL: run}
    space = {"apiVersion": "v1", "kind": "Namespace", "metadata": {
        "name": ns, "labels": {**labels, "pod-security.kubernetes.io/enforce": "restricted"}}}

    def item(kind, name, **fields):
        return {"apiVersion": "apps/v1" if kind == "Deployment" else "v1", "kind": kind,
                "metadata": {"name": name, "namespace": ns, "labels": labels}, **fields}

    # Use the real checkout security context, probes, termination hook and limits.
    docs = yaml.safe_load_all((HERE.parent / "deploy/live/checkout.yaml").read_text())
    template = next(d for d in docs if d["kind"] == "Rollout")["spec"]["template"]
    selector = {"app": "checkout", **labels}
    template["metadata"]["labels"] = selector
    container, = template["spec"]["containers"]
    container.update(image="cloudpilot-sre:local", imagePullPolicy="Never",
                     env=[{"name": "POD_HASH", "value": run}])
    deployment = item("Deployment", "checkout", spec={
        "replicas": 3, "selector": {"matchLabels": selector}, "template": template})
    service = item("Service", "checkout", spec={
        "type": "ClusterIP", "selector": selector, "ports": [{"port": 80, "targetPort": 8080}]})
    validate(deployment, local=True)
    validate(service)
    config = item("ConfigMap", "load", data={"load.js": (HERE / "load.js").read_text()})
    load = item("Pod", "load", spec={
        "automountServiceAccountToken": False, "restartPolicy": "Never",
        "activeDeadlineSeconds": 150, "securityContext": {
            "runAsNonRoot": True, "runAsUser": 12345, "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [{
            "name": "k6", "image": K6,
            "args": ["run", "--quiet", "--no-usage-report", "--log-format=raw", "/test/load.js"],
            "env": [{"name": "HOME", "value": "/tmp"}],
            "resources": {"requests": {"cpu": "100m", "memory": "64Mi"},
                          "limits": {"cpu": "600m", "memory": "256Mi"}},
            "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}},
            "volumeMounts": [{"name": "script", "mountPath": "/test", "readOnly": True},
                             {"name": "scratch", "mountPath": "/tmp"}],
        }],
        "volumes": [{"name": "script", "configMap": {"name": "load"}},
                    {"name": "scratch", "emptyDir": {"sizeLimit": "16Mi"}}],
    })
    return space, [deployment, service, config], load


def verify_owner(meta, run, uid):
    if (not uid or meta["name"] != namespace(run) or meta["uid"] != uid
            or meta.get("labels", {}).get(LABEL) != run):
        raise RuntimeError("Refusing to modify an unverified namespace")


def ready_pods(items, run):
    pods = {}
    for pod in items:
        meta = pod["metadata"]
        if (meta["namespace"] != namespace(run) or meta["labels"].get(LABEL) != run
                or not re.fullmatch("checkout-[a-z0-9]+-[a-z0-9]+", meta["name"])
                or not any(o["kind"] == "ReplicaSet" and o.get("controller")
                           for o in meta.get("ownerReferences", []))):
            raise RuntimeError("Unexpected pod ownership")
        ready = any(c["type"] == "Ready" and c["status"] == "True"
                    for c in pod["status"].get("conditions", []))
        if ready and not meta.get("deletionTimestamp"):
            pods[meta["name"]] = meta["uid"]
    return pods


def replacement(before, current, victim):
    """Require a new identity and both untouched survivors."""
    survivors = {name: uid for name, uid in before.items() if name != victim}
    if (len(before) != 3 or victim not in before or len(current) != 3
            or victim in current or not survivors.items() <= current.items()):
        return None
    name, = current.keys() - survivors.keys()
    return name if current[name] not in before.values() else None


def samples(logs):
    return [json.loads(line[6:]) for line in logs.splitlines() if line.startswith("QUOTE ")]


def evaluate(rows, new_pod, recovery, k6_ok):
    if not rows:
        raise ValueError("No k6 measurements")
    count = len(rows)
    errors = sum(not row["ok"] for row in rows)
    durations = sorted(row["ms"] for row in rows)
    p95 = durations[math.ceil(0.95 * count) - 1]
    served = sum(row["ok"] and row["pod"] == new_pod for row in rows)
    checks = {
        "k6_thresholds": k6_ok,
        "full_load": count >= 1200,
        "correct_quotes": (count - errors) / count >= TARGET,
        "latency": p95 < P95_MS,
        "recovery": 0 <= recovery <= RECOVERY_SECONDS,
        "replacement_served": served > 0,
    }
    return {"requests": count, "errors": errors, "success_percent": round(100 * (1-errors/count), 3),
            "budget_remaining_requests": count // 200 - errors, "p95_ms": round(p95, 3),
            "replacement_quotes": served, "checks": checks, "passed": all(checks.values())}
