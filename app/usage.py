"""Readings fetched for one comparison, held in memory for a short time and never written to disk. They carry no account
number or key: just the half-hourly use, which fuel it is, and which region and tariff codes the account said it is on."""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from datetime import timedelta

from app import clock
from app.config import get_settings
from app.model import Fuel
from app.pricing import Usage

_lock = threading.Lock()


@dataclass
class Session:
    usages: dict[Fuel, Usage]
    region: str = ""
    smart_meter: bool = False
    tariff_codes: dict[Fuel, str] = field(default_factory=dict)
    expires: object = None


_sessions: dict[str, Session] = {}


def put(s: Session) -> str:
    sid = secrets.token_urlsafe(16)
    s.expires = clock.now() + timedelta(minutes=get_settings().usage_ttl_minutes)
    with _lock:
        _purge()
        _sessions[sid] = s
    return sid


def get(sid: str) -> Session | None:
    with _lock:
        _purge()
        return _sessions.get(sid)


def forget(sid: str) -> bool:
    with _lock:
        return _sessions.pop(sid, None) is not None


def _purge() -> None:
    now = clock.now()
    for k in [k for k, v in _sessions.items() if v.expires is not None and v.expires <= now]:  # type: ignore[operator]
        del _sessions[k]


def clear() -> None:
    with _lock:
        _sessions.clear()
