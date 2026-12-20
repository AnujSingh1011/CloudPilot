"""Fail closed on unsafe GitOps output and the rendered monitoring bundle."""

import re
import sys
from pathlib import Path

import yaml


def validate(doc, *, monitoring=False, local=False):
    kind = doc["kind"]
    name = doc["metadata"]["name"]

    def require(condition, reason):
        if not condition:
            raise ValueError(f"{kind}/{name}: {reason}")

    if monitoring:
        if kind == "Namespace":
            require(name == "cloudpilot-monitoring" and
                    doc["metadata"]["labels"].get("pod-security.kubernetes.io/enforce") == "restricted",
                    "restricted namespace required")
            return
        require(doc["metadata"].get("namespace") == "cloudpilot-monitoring", "outside monitoring")
        if kind == "ConfigMap":
            return
        require(kind == "Deployment", "unexpected monitoring resource")
    elif kind == "AnalysisTemplate":
        return
    elif kind == "Service":
        spec = doc["spec"]
        require(spec.get("type", "ClusterIP") == "ClusterIP" and not spec.get("externalIPs")
                and not any(p.get("nodePort") for p in spec["ports"]), "internal services only")
        return

    require(kind in ("Deployment", "Rollout"), "unexpected resource")
    pod = doc["spec"]["template"]["spec"]
    security = pod.get("securityContext", {})
    require(pod.get("automountServiceAccountToken") is False, "disable token automount")
    require(security.get("runAsNonRoot") is True and security.get("runAsUser") != 0,
            "non-root pod required")
    require(security.get("seccompProfile", {}).get("type") == "RuntimeDefault", "use default seccomp")
    require(not any(pod.get(key) for key in ("hostNetwork", "hostPID", "hostIPC")), "host access")
    for volume in pod.get("volumes", []):
        require(set(volume) in ({"name", "emptyDir"}, {"name", "configMap"}), "unsafe volume")
    require(pod.get("containers"), "containers missing")
    for key in ("containers", "initContainers", "ephemeralContainers"):
        for container in pod.get(key, []):
            ctx = container.get("securityContext", {})
            caps = ctx.get("capabilities", {})
            require(not ctx.get("privileged") and ctx.get("allowPrivilegeEscalation") is False,
                    "privilege escalation")
            require(ctx.get("readOnlyRootFilesystem") is True, "writable root")
            require(ctx.get("runAsUser") != 0 and ctx.get("runAsNonRoot", True) is True,
                    "root override")
            require(ctx.get("seccompProfile", {}).get("type", "RuntimeDefault") == "RuntimeDefault",
                    "seccomp override")
            require("ALL" in caps.get("drop", []) and not caps.get("add"), "drop all capabilities")
            require(not any(p.get("hostPort") for p in container.get("ports", [])), "host port")
            for bound in ("requests", "limits"):
                require({"cpu", "memory"} <= container.get("resources", {}).get(bound, {}).keys(),
                        f"missing {bound}")
            if not (local and container.get("imagePullPolicy") == "Never"):
                require(re.search(r"@sha256:[0-9a-f]{64}$", container["image"]), "pin image digest")


def check_release(directory):
    paths = sorted(path for path in directory.rglob("*") if path.is_file())
    if paths != [directory / "checkout.yaml", directory / "traffic.yaml"]:
        raise ValueError("Unexpected GitOps manifest set")
    for path in paths:
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            validate(doc)


if __name__ == "__main__":
    if sys.argv[1] == "--monitoring":
        bundle = list(yaml.safe_load_all(sys.stdin))
        if sorted(doc["kind"] for doc in bundle) != ["ConfigMap", "Deployment", "Namespace"]:
            raise ValueError("Unexpected monitoring manifest set")
        for resource in bundle:
            validate(resource, monitoring=True)
    else:
        check_release(Path(sys.argv[1]))
