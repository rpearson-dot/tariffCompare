"""One shared token for the people who use it. Unset, nothing is served: a tool that holds other people's meter readings does not
start open."""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Request

from app.config import get_settings


def _presented(request: Request) -> str:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return request.headers.get("x-token", "").strip()


async def require_token(request: Request) -> None:
    want = get_settings().api_token.get_secret_value()
    if not want:
        raise HTTPException(503, "TC_API_TOKEN is not set: set it and restart")
    if not hmac.compare_digest(_presented(request).encode(), want.encode()):
        raise HTTPException(401, "the token is missing or wrong")
