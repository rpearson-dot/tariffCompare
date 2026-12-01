"""The one clock. Everything is kept and compared in UTC; the local zone is used only to read a tariff's cheap hours
(an Economy 7 night rate runs on the wall clock, so its hours move with summer time) and to show a date."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.config import get_settings


def zone() -> ZoneInfo:
    return ZoneInfo(get_settings().local_tz)


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return now().astimezone(zone()).date()


def to_local(moment: datetime) -> datetime:
    """A moment as the wall clock reads it. A naive value is taken to be UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(zone())
