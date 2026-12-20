import json
from pathlib import Path

import pytest
import yaml

from gitops.policy import check_release, validate
from gitops.render import render
from previews.model import manifest

BASE = Path("deploy/monitoring")


def test_gitops_output_is_closed_to_extra_resources(tmp_path):
    render("ghcr.io/owner/cloudpilot-checkout@sha256:" + "a" * 64, "c" * 40, tmp_path)
    check_release(tmp_path)
    (tmp_path / "extra.yaml").write_text("kind: Secret")
    with pytest.raises(ValueError, match="manifest set"):
        check_release(tmp_path)


def test_local_and_preview_workloads():
    for name in ("local", "live/checkout", "live/traffic"):
        for doc in yaml.safe_load_all(Path(f"deploy/{name}.yaml").read_text()):
            validate(doc, local=True)
    _, docs = manifest(3, "a" * 40, "2030-01-01T00:00:00Z")
    for doc in docs:
        if doc["kind"] in ("Deployment", "Service"):
            validate(doc, local=True)


def test_monitoring_contract():
    validate(yaml.safe_load((BASE / "namespace.yaml").read_text()), monitoring=True)
    stack = yaml.safe_load((BASE / "stack.yaml").read_text())
    stack["metadata"]["namespace"] = "cloudpilot-monitoring"
    validate(stack, monitoring=True)
    board = json.loads((BASE / "checkout.json").read_text(encoding="utf-8"))
    datasource = yaml.safe_load((BASE / "datasources.yaml").read_text())["datasources"][0]
    assert len({p["id"] for p in board["panels"]}) == 12
    assert all(p["datasource"]["uid"] == datasource["uid"] for p in board["panels"])
    assert datasource["url"] == "http://127.0.0.1:9090"


@pytest.mark.parametrize("change", [
    {"hostNetwork": True},
    {"automountServiceAccountToken": True},
    {"volumes": [{"name": "bad", "hostPath": {"path": "/"}}]},
    {"initContainers": [{"name": "bad", "securityContext": {"privileged": True}}]},
])
def test_unsafe_pod_rejected(change):
    deployment = yaml.safe_load((BASE / "stack.yaml").read_text())
    deployment["spec"]["template"]["spec"].update(change)
    with pytest.raises(ValueError):
        validate(deployment)


@pytest.mark.parametrize("change", [
    {"privileged": True}, {"runAsUser": 0}, {"readOnlyRootFilesystem": False},
    {"allowPrivilegeEscalation": True}, {"capabilities": {"drop": ["ALL"], "add": ["SYS_ADMIN"]}},
    {"seccompProfile": {"type": "Unconfined"}},
])
def test_unsafe_container_rejected(change):
    deployment = yaml.safe_load((BASE / "stack.yaml").read_text())
    deployment["spec"]["template"]["spec"]["containers"][0]["securityContext"].update(change)
    with pytest.raises(ValueError):
        validate(deployment)


def test_reject_mutable_image_and_public_service():
    deployment = yaml.safe_load((BASE / "stack.yaml").read_text())
    deployment["spec"]["template"]["spec"]["containers"][0]["image"] = "example:latest"
    with pytest.raises(ValueError, match="digest"):
        validate(deployment)
    with pytest.raises(ValueError, match="internal"):
        validate({"kind": "Service", "metadata": {"name": "test"}, "spec": {"type": "LoadBalancer"}})
