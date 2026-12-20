import json
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient

from portal import cluster, observe
from portal.__main__ import HOST, create_app
from portal.access import Access
from portal.cluster import Spec
from portal.state import Action, Platform

ORIGIN = "http://" + HOST
SPEC = {"version": "v1", "replicas": 2}


def receipt():
    return dict(name="demo", uid="space", deployment_uid="app", spec=SPEC,
                previous=None, verified=True, revision="initial")


@pytest.mark.parametrize("invalid", ["", "x", "-name", "../abc", "ABC", "env-", "a" * 25])
def test_invalid_namespace(invalid):
    with pytest.raises(ValueError):
        cluster.namespace(invalid)


@pytest.mark.parametrize("version", ["v1", "v2", "local"])
def test_bounded_service_catalog(version):
    space, quota, service, deployment = cluster.manifests("demo", Spec(version=version, replicas=1))
    assert space["metadata"]["name"] == "cloudpilot-dev-demo"
    assert space["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"
    assert quota["spec"]["hard"]["services.loadbalancers"] == "0"
    pod = deployment["spec"]["template"]
    assert service["spec"]["selector"] == pod["metadata"]["labels"]
    container, = pod["spec"]["containers"]
    assert container["image"] == cluster.IMAGES[version]
    assert container["imagePullPolicy"] == "Never"
    assert container["ports"][0]["containerPort"] in (8080, 8765)


def test_reject_foreign_namespace(monkeypatch):
    kube = Mock(return_value=json.dumps({"metadata": {
        "name": "cloudpilot-dev-demo", "uid": "recreated",
        "labels": {cluster.OWNER: cluster.MANAGER}}}))
    monkeypatch.setattr(cluster, "kube", kube)
    with pytest.raises(ValueError, match="ownership"):
        cluster.remove(receipt())
    assert kube.call_count == 1
    assert kube.call_args.args[0] == "get"


def test_delete_carries_namespace_preconditions(monkeypatch):
    meta = {"name": "cloudpilot-dev-demo", "uid": "space", "resourceVersion": "42",
            "labels": {cluster.OWNER: cluster.MANAGER}}
    kube = Mock(side_effect=[json.dumps({"metadata": meta}), "ok", ""])
    monkeypatch.setattr(cluster, "kube", kube)
    cluster.remove(receipt())
    delete = kube.call_args_list[1]
    assert delete.args[2] == "/api/v1/namespaces/cloudpilot-dev-demo"
    assert delete.kwargs["body"]["preconditions"] == {"uid": "space", "resourceVersion": "42"}


@pytest.mark.anyio
async def test_api_origin_token_and_input_validation(tmp_path):
    platform = Platform(tmp_path / "portal.json")
    platform.view = {"connected": True}
    transport = ASGITransport(app=create_app(platform))
    async with AsyncClient(transport=transport, base_url=ORIGIN) as client:
        url = "/api/actions"
        command = {"action": "delete", "name": "cloudpilot"}
        assert (await client.get("/api/platform")).status_code == 401
        transport.app.state.security.owner("test-only passphrase for API")
        headers = {"Origin": ORIGIN, "X-CloudPilot": "portal"}
        login = await client.post("/api/login", headers=headers, json={
            "name": "owner", "password": "test-only passphrase for API"})
        headers["Authorization"] = "Bearer " + login.json()["token"]
        assert (await client.get("/api/platform", headers={"host": "wrong.test"})).status_code == 403
        assert (await client.get("/api/platform", headers={"Sec-Fetch-Site": "cross-site"})).status_code == 403
        assert (await client.post(url, json=command)).status_code == 403
        assert (await client.post(url, json=command, headers={**headers, "Origin": "http://other"})).status_code == 403
        assert (await client.post(url, json=command, headers=headers)).status_code == 409
        for spec in [dict(version="x", replicas=1), dict(version="v1", replicas=4),
                     {**SPEC, "image": "untrusted"}, dict(version="v2", replicas=True)]:
            response = await client.post(url, headers=headers, json={"action": "deploy", "name": "demo",
                                                              "spec": spec})
            assert response.status_code == 422
    assert platform.state()["activity"] == []


def test_rollback_uses_receipt_and_persists(tmp_path, monkeypatch):
    path = tmp_path / "platform.json"
    p = Platform(path)
    p.view = {"connected": True}
    row = receipt()
    p.save(row)
    with pytest.raises(ValueError, match="changed"):
        p.submit(Action(action="delete", name="demo", revision="old"))
    with pytest.raises(ValueError, match="previous"):
        p.submit(Action(action="rollback", name="demo", revision=row["revision"]))
    row["previous"] = {"version": "v2", "replicas": 1}
    p.save(row)
    monkeypatch.setattr(cluster, "local_only", Mock())
    change = Mock()
    monkeypatch.setattr(cluster, "change", change)
    monkeypatch.setattr("threading.Thread.start", lambda thread: thread.run())
    p.submit(Action(action="rollback", name="demo", revision=row["revision"]))
    assert change.call_args.args[1].model_dump() == row["previous"]
    restored = Platform(path)
    assert restored.state()["activity"][0]["status"] == "Succeeded"
    assert restored.data["records"] == p.data["records"]


def test_refuse_parallel_actions_and_live_targets(tmp_path):
    platform = Platform(tmp_path / "platform.json")
    platform.view = {"connected": True}
    with pytest.raises(ValueError, match="isolated"):
        platform.submit(Action(action="drill", name="cloudpilot"))
    platform.active = {"status": "Running"}
    with pytest.raises(ValueError, match="already running"):
        platform.submit(Action(action="drill"))


def test_metrics_ignore_non_numeric_samples(monkeypatch):
    monkeypatch.setattr(observe, "read", lambda *args: {"data": {"result": [
        {"metric": {"__name__": "checkout:budget_remaining"},
         "values": [[100, "NaN"], [110, "0.75"]]}]}})
    assert observe.metrics() == {"budget_remaining": [[110, 0.75]]}


def test_old_timer_cannot_stop_new_forward():
    access = Access()
    proc = Mock()
    proc.poll.return_value = None
    access.sessions["demo"] = (proc, {"url": "http://127.0.0.1:1234", "expires": 0})
    assert access.links() == {}
    access.close("demo", Mock())
    proc.terminate.assert_not_called()
    access.shutdown()
    proc.terminate.assert_called_once()
