from itertools import count

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from checkout import service


@pytest.mark.anyio
async def test_quote_amount_and_invalid_cart(monkeypatch):
    monkeypatch.setattr(service, "VERSION", "v2")
    async with AsyncClient(transport=ASGITransport(app=service.app), base_url="http://checkout") as api:
        response = await api.post("/checkout", json={"sku": "mug", "quantity": 3})
        assert response.status_code == 200
        assert response.json()["total_paise"] == 74700
        for quantity in [0, 51, True, "2"]:
            assert (await api.post("/checkout", json={"sku": "mug", "quantity": quantity})).status_code == 422
        assert (await api.post("/checkout", json={"sku": "other", "quantity": 1})).status_code == 422


@pytest.mark.anyio
async def test_fault_is_measured_and_does_not_trip_liveness(monkeypatch):
    monkeypatch.setattr(service, "VERSION", "faulty")
    monkeypatch.setattr(service, "sequence", count(1))
    async with AsyncClient(transport=ASGITransport(app=service.app), base_url="http://checkout") as api:
        cart = {"sku": "tote", "quantity": 1}
        statuses = [(await api.post("/checkout", json=cart)).status_code for _ in range(8)]
        assert statuses == [200, 200, 200, 503] * 2
        assert (await api.get("/healthz")).status_code == 200
        metrics = (await api.get("/metrics")).text
        assert any('code="503"' in line and 'version="faulty"' in line and line.endswith(' 2.0')
                   for line in metrics.splitlines() if line.startswith("checkout_requests_total"))


def test_canary_gates_are_scoped_to_the_candidate():
    with open("deploy/live/checkout.yaml", encoding="utf-8") as file:
        svc, discovery, analysis, rollout = yaml.safe_load_all(file)
    labels = rollout["spec"]["selector"]["matchLabels"]
    assert svc["spec"]["selector"] == discovery["spec"]["selector"] == labels
    assert discovery["spec"]["clusterIP"] == "None"
    steps = rollout["spec"]["strategy"]["canary"]["steps"]
    assert [s["setWeight"] for s in steps if "setWeight" in s] == [25, 50]
    for gate in [steps[2]["analysis"], steps[5]["analysis"]]:
        assert gate["args"][0]["valueFrom"]["podTemplateHashValue"] == "Latest"
        assert gate["templates"][0]["templateName"] == analysis["metadata"]["name"]
    query = analysis["spec"]["metrics"][0]["provider"]["prometheus"]["query"]
    assert query.count('revision="{{args.revision}}"') == 3
    assert "or vector(-1)" in query
