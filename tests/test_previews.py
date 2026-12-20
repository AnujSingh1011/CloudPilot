import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from previews import __main__ as runner
from previews.model import (REPOSITORY, allocation, check_pr, cleanup_reason,
                            estimate, manifest, namespace, owned)

SHA = "a" * 40
NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
EXPIRES = (NOW + timedelta(hours=1)).isoformat()


def receipt():
    ns, _ = manifest(3, SHA, EXPIRES)
    meta = dict(ns["metadata"], uid="original", resourceVersion="42")
    return meta, dict(pr=3, sha=SHA, uid="original", expires=EXPIRES)


def github():
    return {"number": 3, "state": "open", "user": {"login": "AnujSingh1011"},
            "base": {"repo": {"full_name": REPOSITORY}},
            "head": {"repo": {"full_name": REPOSITORY}, "sha": SHA}}


@pytest.mark.parametrize("bad", ["../default", 0, -1, "01", "1/other", "kube-system"])
def test_namespace_rejects_untrusted_names(bad):
    with pytest.raises(ValueError):
        namespace(bad)


def test_build_requires_exact_personal_pr():
    assert check_pr(github(), 3, SHA) == "open"
    for edit in (lambda p: p.update(state="closed"), lambda p: p.update(number=5),
                 lambda p: p["user"].update(login="someone"),
                 lambda p: p["head"].update(sha="0" * 40),
                 lambda p: p["head"].update(repo=None),
                 lambda p: p["head"]["repo"].update(full_name="fork/CloudPilot")):
        data = github()
        edit(data)
        with pytest.raises(ValueError):
            check_pr(data, 3, SHA)


def test_preview_scope_and_no_billable_services():
    ns, objects = manifest(3, SHA, EXPIRES)
    assert ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"
    assert all(o["metadata"]["namespace"] == namespace(3) for o in objects)
    quota, limit, svc, deployment = [o["spec"] for o in objects]
    assert quota["hard"]["pods"] == "2"
    for key in ("persistentvolumeclaims", "services.loadbalancers", "services.nodeports"):
        assert quota["hard"][key] == "0"
    assert svc["type"] == "ClusterIP"
    assert svc["selector"] == deployment["selector"]["matchLabels"]
    pod = deployment["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    container, = pod["containers"]
    assert container["image"] == "cloudpilot-preview:" + SHA
    assert container["imagePullPolicy"] == "Never"
    assert container["resources"]["requests"] == limit["limits"][0]["defaultRequest"]


def test_expiry_wins_even_without_github():
    _, record = receipt()
    offline = Mock(side_effect=OSError("offline"))
    assert cleanup_reason(record, datetime.fromisoformat(EXPIRES), offline) == "expired"
    offline.assert_not_called()
    with pytest.raises(OSError):
        cleanup_reason(record, NOW, offline)
    assert cleanup_reason(record, NOW, lambda _: "open") is None
    assert cleanup_reason(record, NOW, lambda _: "closed") == "closed"


def test_cleanup_refuses_replacement_or_relabel(monkeypatch):
    call = Mock()
    monkeypatch.setattr(runner, "kube", call)
    for change in (dict(uid="replacement"), dict(name="cloudpilot"), dict(labels={}), dict(annotations={})):
        meta, record = receipt()
        meta.update(change)
        assert not owned(meta, record)
        monkeypatch.setattr(runner, "metadata", lambda _: meta)
        with pytest.raises(ValueError):
            runner.remove(record, "expired")
    call.assert_not_called()


def test_closed_pr_sweep_is_dry_by_default_then_guards_delete(tmp_path, monkeypatch):
    meta, record = receipt()
    meta["uid"] = record["uid"] = "beec6296-7bc4-483f-b2d0-885830c912a8"
    monkeypatch.setattr(runner, "RECORDS", tmp_path)
    monkeypatch.setattr(runner, "utc", lambda: NOW)
    monkeypatch.setattr(runner, "github_state", lambda n: "closed")
    monkeypatch.setattr(runner, "metadata", Mock(side_effect=[meta, None]))
    kube = Mock()
    monkeypatch.setattr(runner, "kube", kube)
    path = runner.record_path(3)
    path.write_text(json.dumps(record))
    assert not runner.sweep()
    kube.assert_not_called()
    assert not runner.sweep(True)
    assert not path.exists()
    assert kube.call_args.args == ("delete", "--raw", "/api/v1/namespaces/cloudpilot-pr-3", "-f", "-")
    assert kube.call_args.kwargs["body"]["preconditions"] == {"uid": record["uid"], "resourceVersion": "42"}


def test_local_cluster_guard(monkeypatch):
    for url, node in (("https://example.org", "cloudpilot-control-plane"), ("https://127.0.0.1:1234", "other")):
        monkeypatch.setattr(runner, "kube", Mock(side_effect=[url, node]))
        with pytest.raises(ValueError):
            runner.local_only()


def test_cost_model_and_minimal_permissions():
    docs = list(yaml.safe_load_all(Path("deploy/cost/opencost.yaml").read_text()))
    pricing = next(d for d in docs if d["kind"] == "ConfigMap")
    rates = json.loads(pricing["data"]["default.json"])
    assert estimate(120, rates)["requested_usd_for_ttl"] == pytest.approx(0.0035)
    for doc in docs:
        if doc["kind"] in ("Role", "ClusterRole"):
            for rule in doc["rules"]:
                assert set(rule["verbs"]) <= {"get", "watch", "list"}
                assert not {"secrets", "nodes/proxy", "*"} & set(rule["resources"])
                if "configmaps" in rule["resources"]:
                    assert doc["kind"] == "Role" and doc["metadata"]["namespace"] == "cloudpilot-cost"


def test_allocation_is_namespace_specific_and_missing_is_not_zero():
    name = namespace(3)
    sample = {name: {"totalCost": 0.001, "minutes": 1}, "other": {"totalCost": 25}}
    assert allocation({"code": 200, "data": [sample, sample]}, name) == 0.002
    assert allocation({"code": 200, "data": [sample]}, namespace(4)) is None
    assert allocation({"code": 200, "data": [{name: {"minutes": -1}}]}, name) is None
    for invalid in (-1, float("nan"), "not measured"):
        with pytest.raises(ValueError):
            allocation({"code": 200, "data": [{name: {"minutes": 1, "totalCost": invalid}}]}, name)
