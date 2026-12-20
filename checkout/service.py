"""Stateless price quotes. The lab never places orders or takes payments."""

import os
from itertools import count
from typing import Literal

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="CloudPilot checkout")
VERSION = os.getenv("RELEASE", "v1")
HASH = os.getenv("POD_HASH", "local")
POD = os.getenv("HOSTNAME", "local")
PRICES = {"notebook": 12500, "mug": 24900, "tote": 39900}
sequence = count(1)
requests = Counter("checkout_requests", "Valid quote requests", ["revision", "version", "code"])
for code in ("200", "503"):
    requests.labels(HASH, VERSION, code)


class Cart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: Literal["notebook", "mug", "tote"]
    quantity: int = Field(ge=1, le=50, strict=True)


@app.get("/healthz")
async def health():
    return {"pod": POD, "version": VERSION}


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/checkout")
async def checkout(cart: Cart):
    identity = {"pod": POD, "version": VERSION, "revision": HASH}
    # Exercise the failure path through real HTTP without crashing the pod.
    if VERSION == "faulty" and next(sequence) % 4 == 0:
        requests.labels(HASH, VERSION, "503").inc()
        return JSONResponse({**identity, "error": "Injected quote failure"}, status_code=503)
    requests.labels(HASH, VERSION, "200").inc()
    return {**identity, **cart.model_dump(), "currency": "INR",
            "total_paise": PRICES[cart.sku] * cart.quantity}
