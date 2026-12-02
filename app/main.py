"""The web application: the page, its static files, a health check and the API."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from app import page, store
from app.api import router
from app.config import get_settings, version

log = logging.getLogger("tariffcompare")

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    s = get_settings()
    if not s.api_token.get_secret_value():
        log.warning("TC_API_TOKEN is not set: every request to the API will be refused")
    store.migrate()
    log.info("Tariff Compare %s started", version())
    yield


app = FastAPI(
    title="Tariff Compare", version=version(), docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
)
app.include_router(router)


@app.middleware("http")
async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index() -> str:
    return page.HTML


@app.get("/static/app.css", include_in_schema=False)
async def css() -> Response:
    return Response(page.CSS, media_type="text/css")


@app.get("/static/app.js", include_in_schema=False)
async def js() -> Response:
    return Response(page.JS, media_type="text/javascript")


ICON = (Path(__file__).parent / "static" / "icon.svg").read_bytes()


@app.get("/static/icon.svg", include_in_schema=False)
async def icon() -> Response:
    return Response(ICON, media_type="image/svg+xml")


STAMP = (Path(__file__).parent / "static" / "stamp.svg").read_bytes()


@app.get("/static/stamp.svg", include_in_schema=False)
async def stamp() -> Response:
    return Response(STAMP, media_type="image/svg+xml")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(ICON, media_type="image/svg+xml")


@app.get("/health", include_in_schema=False)
async def health() -> JSONResponse:
    try:
        store.list_tariffs()
    except Exception:
        log.exception("health check failed")
        return JSONResponse({"ok": False}, status_code=503)
    return JSONResponse({"ok": True, "version": version()})
