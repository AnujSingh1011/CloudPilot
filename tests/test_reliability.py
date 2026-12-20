import pytest

from reliability.__main__ import cluster
from reliability.model import (LABEL, evaluate, namespace, ready_pods, replacement, resources,
                               samples, verify_owner)

RUN = "0123456789ab"
BEFORE = {"checkout-r-a": "a", "checkout-r-b": "b", "checkout-r-c": "c"}
AFTER = {"checkout-r-d": "d", "checkout-r-b": "b", "checkout-r-c": "c"}


def test_cluster_selection_is_fixed():
    assert cluster({"KUBECONFIG": "elsewhere"}) == ("cloudpilot", ".local/kubeconfig")
    env = dict(GITHUB_ACTIONS="true", GITHUB_RUN_ID="12", GITHUB_RUN_ATTEMPT="3",
               GITHUB_EVENT_NAME="pull_request", RUNNER_ENVIRONMENT="github-hosted", KUBECONFIG="ci")
    assert cluster(env) == ("preview-12-3", "ci")
    with pytest.raises(RuntimeError):
        cluster({**env, "RUNNER_ENVIRONMENT": "self-hosted"})


def test_restricted_ephemeral_workload():
    space, objects, load = resources(RUN)
    assert space["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"
    assert all(d["metadata"]["namespace"] == namespace(RUN) for d in [*objects, load])
    deployment, svc, config = objects
    assert deployment["spec"]["replicas"] == 3
    assert deployment["spec"]["template"]["metadata"]["labels"] == svc["spec"]["selector"]
    assert "http://checkout:80/checkout" in config["data"]["load.js"]
    assert load["spec"]["automountServiceAccountToken"] is False
    assert load["spec"]["activeDeadlineSeconds"] == 150
    assert load["spec"]["restartPolicy"] == "Never"
    container, = load["spec"]["containers"]
    assert "@sha256:" in container["image"]
    assert "--no-usage-report" in container["args"]
    assert container["securityContext"]["readOnlyRootFilesystem"]


@pytest.mark.parametrize("change", [
    {"name": "cloudpilot"}, {"uid": "another"}, {"labels": {}},
])
def test_refuse_unowned_cleanup(change):
    meta = {"name": namespace(RUN), "uid": "created", "labels": {LABEL: RUN}}
    verify_owner(meta, RUN, "created")
    with pytest.raises(RuntimeError):
        verify_owner({**meta, **change}, RUN, "created")


def test_only_ready_owned_replicas():
    pod = {"metadata": {"name": "checkout-r-a", "namespace": namespace(RUN),
                        "labels": {LABEL: RUN}, "uid": "a",
                        "ownerReferences": [{"kind": "ReplicaSet", "controller": True}]},
           "status": {"conditions": [{"type": "Ready", "status": "True"}]}}
    assert ready_pods([pod], RUN) == {"checkout-r-a": "a"}
    pod["metadata"]["deletionTimestamp"] = "now"
    assert ready_pods([pod], RUN) == {}
    pod["metadata"]["namespace"] = "cloudpilot"
    with pytest.raises(RuntimeError):
        ready_pods([pod], RUN)


def test_recovery_requires_new_identity_and_both_survivors():
    assert replacement(BEFORE, AFTER, "checkout-r-a") == "checkout-r-d"
    for current in [BEFORE, {**AFTER, "checkout-r-d": "a"}, {**AFTER, "checkout-r-b": "z"}, {}]:
        assert replacement(BEFORE, current, "checkout-r-a") is None


def test_k6_samples_ignore_non_measurements():
    assert samples('warning\nQUOTE {"ms":2}\n') == [{"ms": 2}]
    with pytest.raises(ValueError):
        evaluate([], "new", 2, True)


@pytest.mark.parametrize("errors,ms,seconds,total,served,k6,expected", [
    (6, 249, 30, 1200, True, True, True),
    (7, 25, 1, 1200, True, True, False),
    (0, 250, 5, 1200, True, True, False),
    (0, 10, 31, 1200, True, True, False),
    (0, 10, 5, 1199, True, True, False),
    (0, 10, 5, 1200, False, True, False),
    (0, 10, 5, 1200, True, False, False),
])
def test_budget_latency_recovery_and_evidence(errors, ms, seconds, total, served, k6, expected):
    rows = [{"ok": i >= errors, "ms": ms, "pod": "new" if served else "old"}
            for i in range(total)]
    result = evaluate(rows, "new", seconds, k6)
    assert result["passed"] is expected
    assert result["budget_remaining_requests"] == total // 200 - errors
