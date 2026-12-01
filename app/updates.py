"""Is a newer release out? Asked of GitHub at most every six hours and shown on the page, so you know when to press Update in
Unraid's Docker tab. It changes nothing: Unraid replaces the container; this only tells you."""

from __future__ import annotations

import re
from datetime import timedelta

import httpx

from app import clock
from app.config import get_settings, version

TTL = timedelta(hours=6)
_cache: dict[str, object] = {}


def _tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def newer(latest: str, running: str) -> bool:
    return _tuple(latest) > _tuple(running)


async def check(*, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, object]:
    s = get_settings()
    running = version()
    out: dict[str, object] = {"running": running, "latest": None, "newer": False, "checked": None}
    if not s.update_check:
        return out
    at = _cache.get("at")
    if isinstance(at, type(clock.now())) and clock.now() - at < TTL:
        return {**out, **{k: _cache[k] for k in ("latest", "newer", "checked") if k in _cache}, "running": running}
    try:
        async with httpx.AsyncClient(timeout=10.0, transport=transport) as c:
            r = await c.get(
                f"https://api.github.com/repos/{s.github_repo}/releases/latest",
                headers={"Accept": "application/vnd.github+json"},
            )
        if r.status_code == 200:
            tag = str(r.json().get("tag_name", "")).lstrip("v")
            if re.fullmatch(r"\d+\.\d+\.\d+", tag):
                out.update(latest=tag, newer=newer(tag, running), checked=clock.now().isoformat())
    except (httpx.HTTPError, ValueError):
        pass
    _cache.update(at=clock.now(), latest=out["latest"], newer=out["newer"], checked=out["checked"])
    return out


def forget() -> None:
    _cache.clear()
