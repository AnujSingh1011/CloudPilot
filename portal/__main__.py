"""Run with python -m portal from the repository root."""

import secrets
import threading
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from previews.__main__ import ROOT

from .state import Action, Platform

HOST = "127.0.0.1:8788"
DIST = ROOT / "web/dist-platform"


def create_app(platform):
    token = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(app):
        watcher = threading.Thread(target=platform.poll, daemon=True)
        watcher.start()
        try:
            yield
        finally:
            platform.stop.set()
            platform.access.shutdown()
            platform.wake.set()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def loopback(request: Request, call_next):
        headers = request.headers
        if headers.get("host") != HOST or headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Open the local platform URL directly."}, 403)
        if request.method != "GET" and (
            headers.get("origin") != "http://" + HOST or
            not secrets.compare_digest(headers.get("x-cloudpilot", "").encode(), token.encode())
        ):
            return JSONResponse({"detail": "Reload the portal and try again."}, 403)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.get("/api/platform")
    def state():
        return {**platform.state(), "token": token}

    @app.post("/api/actions", status_code=202)
    def action(cmd: Action):
        try:
            return {"id": platform.submit(cmd)}
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app


if __name__ == "__main__":
    uvicorn.run(create_app(Platform()), host="127.0.0.1", port=8788, proxy_headers=False)
