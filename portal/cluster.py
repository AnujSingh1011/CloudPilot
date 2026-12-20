"""Constrained Kubernetes operations for the single-user CloudPilot portal."""

import json
import re
import time
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from gitops.policy import validate
from previews.__main__ import ROOT, kube, local_only

OWNER = "app.kubernetes.io/managed-by"
MANAGER = "cloudpilot-portal"
IMAGES = {"v1": "cloudpilot-checkout:v1", "v2": "cloudpilot-checkout:v2",
          "local": "cloudpilot:local"}


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal["v1", "v2", "local"]
    replicas: int = Field(ge=1, le=3)


def namespace(name):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,22}[a-z0-9]", name):
        raise ValueError("Use 2–24 lowercase letters, digits or hyphens. Start with a letter.")
    return "cloudpilot-dev-" + name


def manifests(name, spec):
    ns = namespace(name)
    labels = {OWNER: MANAGER, "app": "workload"}
    lab = spec.version == "local"
    if lab:
        if spec.replicas != 1:
            raise ValueError("Release Lab stores state in a single replica.")
        dep, svc = yaml.safe_load_all((ROOT / "deploy/local.yaml").read_text())
    else:
        svc, _, _, rollout = yaml.safe_load_all((ROOT / "deploy/live/checkout.yaml").read_text())
        template = rollout["spec"]["template"]
        container, = template["spec"]["containers"]
        container["image"] = IMAGES[spec.version]
        container["env"] = [{"name": "POD_HASH", "value": spec.version}]
        dep = {"kind": "Deployment", "apiVersion": "apps/v1", "spec": {
            "template": template, "strategy": {"type": "RollingUpdate",
            "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1}}}}
    dep["spec"].update(replicas=spec.replicas, selector={"matchLabels": labels},
                       revisionHistoryLimit=3, progressDeadlineSeconds=90)
    dep["spec"]["template"]["metadata"]["labels"] = labels
    svc["spec"]["selector"] = labels
    for doc in (dep, svc):
        doc["metadata"] = {"namespace": ns, "name": "workload", "labels": labels}
        validate(doc, local=True)
    space = {"kind": "Namespace", "apiVersion": "v1", "metadata": {"name": ns, "labels": {
        OWNER: MANAGER, "pod-security.kubernetes.io/enforce": "restricted"}}}
    quota = {"kind": "ResourceQuota", "apiVersion": "v1",
             "metadata": {"namespace": ns, "name": "limits"}, "spec": {"hard": {
                 "services": "1", "pods": "4", "count/deployments.apps": "1",
                 "requests.cpu": "200m", "requests.memory": "256Mi",
                 "services.loadbalancers": "0", "services.nodeports": "0",
                 "persistentvolumeclaims": "0"}}}
    return space, quota, svc, dep


def owned(record):
    ns = namespace(record["name"])
    meta = json.loads(kube("get", "namespace", ns, "-o", "json"))["metadata"]
    if (not record.get("uid") or meta["name"] != ns or meta["uid"] != record["uid"]
            or meta.get("labels", {}).get(OWNER) != MANAGER or meta.get("deletionTimestamp")):
        raise ValueError("Namespace ownership changed. No action taken.")
    return meta


def deployment(record):
    ns = namespace(record["name"])
    dep = json.loads(kube("-n", ns, "get", "deployment/workload", "-o", "json"))
    meta = dep["metadata"]
    if (not record.get("deployment_uid") or meta["uid"] != record["deployment_uid"]
            or meta.get("labels", {}).get(OWNER) != MANAGER):
        raise ValueError("Deployment ownership changed.")
    return dep


def create(name, spec, save):
    space, quota, svc, dep = manifests(name, spec)
    meta = json.loads(kube("create", "-f", "-", "-o", "json", body=space))["metadata"]
    record = {"name": name, "uid": meta["uid"], "spec": spec.model_dump(),
              "previous": None, "created": time.time(), "verified": False}
    # Persist even partial creations so they can be removed safely.
    save(record)
    owned(record)
    for obj in (quota, svc, dep):
        result = json.loads(kube("create", "-f", "-", "-o", "json", body=obj))
    record["deployment_uid"] = result["metadata"]["uid"]
    save(record)
    verify(record, save)


def verify(record, save):
    ns = namespace(record["name"])
    kube("-n", ns, "rollout", "status", "deployment/workload", "--timeout=100s", timeout=110)
    owned(record)
    dep = deployment(record)
    spec = record["spec"]
    version = spec["version"]
    if (dep["spec"]["template"]["spec"]["containers"][0]["image"] != IMAGES[version]
            or dep["status"].get("readyReplicas", 0) != spec["replicas"]):
        raise ValueError("Unexpected rollout. Check the deployment before continuing.")
    health = json.loads(kube("get", "--raw", f"/api/v1/namespaces/{ns}/services/workload:80/proxy/healthz"))
    if not (health.get("status") == "ok" if version == "local" else health.get("version") == version):
        raise ValueError("Service health check returned a different revision.")
    record["verified"] = True
    save(record)


def change(record, spec, save):
    name = record["name"]
    old = record["spec"]
    if (old["version"] == "local") != (spec.version == "local"):
        raise ValueError("Cannot switch service templates in place.")
    if old == spec.model_dump():
        raise ValueError("Choose a different version or replica count.")
    owned(record)
    dep = deployment(record)
    desired = manifests(name, spec)[-1]["spec"]
    patch = [{"op": "test", "path": "/metadata/" + key, "value": dep["metadata"][key]}
             for key in ("uid", "resourceVersion")]
    patch += [{"op": "replace", "path": "/spec/" + key, "value": desired[key]}
              for key in ("replicas", "template")]
    kube("-n", namespace(name), "patch", "deployment/workload", "--type=json", "-p", json.dumps(patch))
    record.update(previous=old if record["verified"] else record["previous"],
                  spec=spec.model_dump(), verified=False)
    save(record)
    verify(record, save)


def remove(record):
    meta = owned(record)
    ns = namespace(record["name"])
    kube("delete", "--raw", "/api/v1/namespaces/" + ns, "-f", "-", body={
        "apiVersion": "v1", "kind": "DeleteOptions",
        "preconditions": {"uid": record["uid"], "resourceVersion": meta["resourceVersion"]}})
    for _ in range(65):
        if not kube("get", "namespace", ns, "--ignore-not-found", "-o", "name"):
            return
        time.sleep(1)
    raise TimeoutError("Namespace removal is still pending.")
