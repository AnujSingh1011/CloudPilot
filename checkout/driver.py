"""Generate fresh TCP connections so Kubernetes can balance each request."""

import asyncio
import json
import time
from collections import deque
from contextlib import asynccontextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from checkout.service import Cart

samples = deque(maxlen=900)


def quote(cart):
    started = time.monotonic()
    connection = HTTPConnection("checkout", 80, timeout=2)
    try:
        connection.request("POST", "/checkout", cart.model_dump_json(),
                           {"Content-Type": "application/json", "Connection": "close"})
        response = connection.getresponse()
        result = json.loads(response.read())
        status = response.status
    except (OSError, HTTPException, ValueError):
        result, status = {"error": "Checkout unavailable", "version": "unknown", "pod": "—"}, 502
    finally:
        connection.close()
    return {**result, "status": status, "at": time.time(),
            "ms": round((time.monotonic() - started) * 1000, 1)}


async def generate():
    cart = Cart(sku="notebook", quantity=2)
    while True:
        samples.append(await asyncio.to_thread(quote, cart))
        await asyncio.sleep(0.1)


@asynccontextmanager
async def lifespan(app):
    async with asyncio.TaskGroup() as group:
        task = group.create_task(generate())
        try:
            yield
        finally:
            task.cancel()


app = FastAPI(title="CloudPilot traffic console", lifespan=lifespan)


@app.get("/")
async def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/healthz")
async def health():
    return {"status": "ok"}


@app.post("/quote")
async def send(cart: Cart):
    result = await asyncio.to_thread(quote, cart)
    return JSONResponse(result, status_code=result["status"])


@app.get("/traffic")
async def traffic():
    now = time.time()
    window = [item for item in samples if item["at"] >= now - 60]
    failures = [item for item in window if item["status"] != 200]
    counts = {}
    for item in window:
        pod = item["pod"]
        record = counts.setdefault(pod, dict(pod=pod, version=item["version"], hits=0, errors=0))
        record["hits"] += 1
        record["errors"] += int(item["status"] != 200)
    return {"time": now, "requests": len(window), "errors": len(failures),
            "pods": list(counts.values()), "recent": window[-5:][::-1],
            "last_error": failures[-1] if failures else None}
