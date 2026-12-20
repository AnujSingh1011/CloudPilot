import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from time import time

from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, generate_latest
from pydantic import BaseModel, ConfigDict

from cloudpilot.engine import Lab, Scenario


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Scenario


def create_app(*, simulate=True):
    registry = CollectorRegistry()
    traffic = Counter("cloudpilot_simulated_requests", "Synthetic requests", ["route"], registry=registry)
    errors = Counter("cloudpilot_simulated_errors", "Synthetic failures", registry=registry)
    outcomes = Counter("cloudpilot_releases", "Completed lab releases", ["outcome"], registry=registry)
    weight = Gauge("cloudpilot_canary_percent", "Target traffic share", registry=registry)
    lab = Lab(int(time()))
    weight.set_function(lambda: lab.active.weight if lab.active else 0)

    async def run():
        while True:
            await asyncio.sleep(1)
            active = lab.active
            sample = lab.tick(int(time()))
            for route in ("stable", "canary"):
                traffic.labels(route).inc(sample[route])
            errors.inc(sample["errors"])
            if active and not lab.active:
                outcomes.labels(active.status).inc()

    @asynccontextmanager
    async def lifespan(app):
        async with asyncio.TaskGroup() as group:
            task = group.create_task(run()) if simulate else None
            app.state.clock = task
            try:
                yield
            finally:
                if task:
                    task.cancel()

    app = FastAPI(title="CloudPilot release lab", lifespan=lifespan)

    @app.get("/healthz")
    async def health():
        if simulate and app.state.clock.done():
            raise HTTPException(503, "Simulation clock stopped")
        return {"status": "ok"}

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/state")
    async def state():
        return lab.snapshot()

    @app.post("/api/releases", status_code=201)
    async def release(request: Request):
        try:
            lab.start(request.scenario, int(time()))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return lab.snapshot()

    @app.post("/api/releases/{version}/abort")
    async def abort(version: str):
        if not lab.active or lab.active.version != version:
            raise HTTPException(409, "This release is no longer active.")
        lab.finish("Aborted", int(time()))
        outcomes.labels("Aborted").inc()
        return lab.snapshot()

    dist = Path(__file__).resolve().parent.parent / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app


app = create_app()
