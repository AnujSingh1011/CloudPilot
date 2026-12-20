"""Policy and Kubernetes resources for disposable checkout previews."""

import math
import re
from datetime import datetime

REPOSITORY = "AnujSingh1011/CloudPilot"
MANAGER = "cloudpilot-preview"
PR_LABEL = "cloudpilot.dev/pr"
OWNER = "app.kubernetes.io/managed-by"
SOURCE = "cloudpilot.dev/source"
EXPIRY = "cloudpilot.dev/expires-at"
CPU_M = 50
MEMORY_MI = 64


def namespace(pr):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", str(pr)):
        raise ValueError("Expected a positive PR number")
    return f"cloudpilot-pr-{pr}"


def check_pr(data, number, sha=None):
    if (data["number"] != number or data["base"]["repo"]["full_name"] != REPOSITORY
            or data["state"] not in ("open", "closed")):
        raise ValueError("Unverified pull request")
    if sha is not None and (
        data["state"] != "open" or not re.fullmatch("[0-9a-f]{40}", sha)
        or (data["head"].get("repo") or {}).get("full_name") != REPOSITORY
        or data["head"]["sha"] != sha or data["user"]["login"] != "AnujSingh1011"
    ):
        raise ValueError("Require an open owner PR in this repository at the reviewed commit")
    return data["state"]


def manifest(pr, sha, expires):
    name = namespace(pr)
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Expected a full commit SHA")
    labels = {OWNER: MANAGER, PR_LABEL: str(pr)}
    ns = {
        "apiVersion": "v1", "kind": "Namespace",
        "metadata": {
            "name": name,
            "labels": {**labels, "pod-security.kubernetes.io/enforce": "restricted"},
            "annotations": {SOURCE: sha, EXPIRY: expires},
        },
    }

    def resource(kind, spec, version="v1"):
        return {"apiVersion": version, "kind": kind,
                "metadata": {"name": "checkout", "namespace": name, "labels": labels},
                "spec": spec}

    quota = resource("ResourceQuota", {"hard": {
        "pods": "2", "requests.cpu": "200m", "requests.memory": "256Mi",
        "limits.cpu": "600m", "limits.memory": "384Mi", "services": "1",
        "services.loadbalancers": "0", "services.nodeports": "0",
        "persistentvolumeclaims": "0", "count/deployments.apps": "1",
    }})
    limits = resource("LimitRange", {"limits": [{
        "type": "Container", "max": {"cpu": "300m", "memory": "192Mi"},
        "default": {"cpu": "250m", "memory": "160Mi"},
        "defaultRequest": {"cpu": "50m", "memory": "64Mi"},
    }]})
    selector = {"app": "checkout", PR_LABEL: str(pr)}
    service = resource("Service", {"type": "ClusterIP", "selector": selector,
                                   "ports": [{"port": 80, "targetPort": 8080}]})
    pod = {
        "automountServiceAccountToken": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 10001,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [{
            "name": "checkout", "image": f"cloudpilot-preview:{sha}", "imagePullPolicy": "Never",
            "ports": [{"containerPort": 8080}],
            "env": [{"name": "POD_HASH", "value": sha[:12]}],
            "resources": {"requests": {"cpu": f"{CPU_M}m", "memory": f"{MEMORY_MI}Mi"},
                          "limits": {"cpu": "250m", "memory": "160Mi"}},
            "readinessProbe": {"httpGet": {"path": "/healthz", "port": 8080}, "periodSeconds": 2},
            "securityContext": {"allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
        }],
    }
    deploy = resource("Deployment", {
        "replicas": 1, "selector": {"matchLabels": selector},
        "template": {"metadata": {"labels": {**labels, **selector}}, "spec": pod},
    }, "apps/v1")
    return ns, [quota, limits, service, deploy]


def owned(meta, record):
    """Require the original namespace identity, not just matching labels."""
    pr = record["pr"]
    labels = meta.get("labels", {})
    annotations = meta.get("annotations", {})
    return bool(record.get("uid") and meta.get("uid") == record["uid"]
                and meta.get("name") == namespace(pr)
                and labels.get(OWNER) == MANAGER and labels.get(PR_LABEL) == str(pr)
                and annotations.get(SOURCE) == record["sha"]
                and annotations.get(EXPIRY) == record["expires"])


def cleanup_reason(record, now, state):
    if datetime.fromisoformat(record["expires"]) <= now:
        return "expired"
    return "closed" if state(record["pr"]) == "closed" else None


def estimate(minutes, rates):
    hourly = CPU_M / 1000 * float(rates["CPU"]) + MEMORY_MI / 1024 * float(rates["RAM"])
    return {"requested_usd_per_hour": round(hourly, 8),
            "requested_usd_for_ttl": round(hourly * minutes / 60, 8)}


def allocation(payload, name):
    """A missing or partial sample is not evidence of zero cost."""
    if payload.get("code") != 200 or not isinstance(payload.get("data"), list):
        raise ValueError("Invalid OpenCost response")
    rows = [group[name] for group in payload["data"] if group and name in group]
    if not rows or any(row.get("minutes", 0) <= 0 for row in rows):
        return None
    costs = [row["totalCost"] for row in rows]
    if any(type(value) not in (float, int) or not math.isfinite(value) or value < 0 for value in costs):
        raise ValueError("Invalid OpenCost allocation")
    return round(sum(costs), 9)
