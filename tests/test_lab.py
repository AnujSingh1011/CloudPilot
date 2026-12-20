import pytest
from httpx import ASGITransport, AsyncClient

from cloudpilot.engine import Lab, WINDOW
from cloudpilot.main import create_app


def advance(lab, start, steps):
    for i in range(steps):
        lab.tick(start + i + 1)


def test_promotion_then_rollback_restores_latest_stable():
    lab = Lab(0)
    lab.start("healthy", 0)
    for stage, weight in enumerate((10, 50, 100)):
        assert lab.active.weight == weight
        advance(lab, stage * WINDOW, WINDOW)
    assert lab.active is None
    assert lab.stable == "v1.0.1"
    lab.start("faulty", 20)
    advance(lab, 20, WINDOW * 2)
    assert lab.stable == "v1.0.1"
    assert lab.active is None
    assert lab.history[0]["status"] == "Rolled back"
    assert lab.history[0]["errors"] > 0
    assert lab.tick(33)["canary"] == 0


def test_no_early_decision_or_concurrent_release():
    lab = Lab(0)
    lab.start("faulty", 0)
    advance(lab, 0, WINDOW * 2 - 1)
    assert lab.active.weight == 50
    assert lab.active.errors > 0
    with pytest.raises(ValueError):
        lab.start("healthy", 11)
    lab.finish("Aborted", 12)
    assert lab.stable == "v1.0.0"


@pytest.mark.anyio
async def test_api_validation_conflict_and_stale_abort():
    transport = ASGITransport(app=create_app(simulate=False))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/healthz")).status_code == 200
        assert len((await client.get("/api/state")).json()["samples"]) == 60
        assert (await client.post("/api/releases", json={"scenario": "x"})).status_code == 422
        data = {"scenario": "healthy"}
        assert (await client.post("/api/releases", json=data)).status_code == 201
        assert (await client.post("/api/releases", json=data)).status_code == 409
        assert (await client.post("/api/releases/v1.0.1/abort")).status_code == 200
        await client.post("/api/releases", json=data)
        assert (await client.post("/api/releases/v1.0.1/abort")).status_code == 409
        metrics = (await client.get("/metrics")).text
        assert "cloudpilot_canary_percent 10.0" in metrics
        assert 'cloudpilot_releases_total{outcome="Aborted"} 1.0' in metrics
