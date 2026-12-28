"""What a year of use would cost on a tariff, and how a set of tariffs ranks. Pure: readings and tariffs in, money out.

Money is pounds including VAT, whichever way the tariff was published (a tariff quoted without VAT is put on the
same footing). Readings are kept in UTC; a tariff's cheap hours are read on the wall clock (app.clock)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app import clock
from app.model import Band, Fuel, Rate, Tariff

# Under this many days of readings a year's cost is a weak guess, and says so
MIN_DAYS = 28
DEFAULT_OFF_PEAK_SHARE = 0.35


class Unpriceable(Exception):
    """The tariff cannot be priced on this use, for a reason a person can read."""


@dataclass(frozen=True)
class Usage:
    fuel: Fuel
    # (start of the half hour in UTC, kWh); empty when only a yearly total is known
    intervals: tuple[tuple[datetime, float], ...] = ()
    annual_kwh: float | None = None
    # Without half-hourly readings, the share of use in the cheaper hours of a two-rate tariff
    off_peak_share: float | None = None
    days: float = 0.0
    note: str = ""

    @property
    def has_intervals(self) -> bool:
        return bool(self.intervals)

    def total_kwh(self) -> float:
        return sum(k for _t, k in self.intervals) if self.intervals else float(self.annual_kwh or 0)


@dataclass
class Line:
    label: str
    kwh: float
    pence_per_kwh: float
    pounds: float


@dataclass
class Quote:
    tariff: Tariff
    annual_pounds: float
    energy_pounds: float
    standing_pounds: float
    lines: list[Line] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


def usage_from_readings(fuel: Fuel, readings: list[tuple[datetime, float]], note: str = "") -> Usage:
    rows = tuple(sorted((t if t.tzinfo else t.replace(tzinfo=UTC), k) for t, k in readings))
    days = 0.0
    if rows:
        days = max((rows[-1][0] - rows[0][0]).total_seconds() / 86400 + 1 / 48, 0.0)
    return Usage(fuel, intervals=rows, days=days, note=note)


def usage_from_annual(fuel: Fuel, annual_kwh: float, off_peak_share: float | None = None) -> Usage:
    return Usage(fuel, annual_kwh=annual_kwh, off_peak_share=off_peak_share, days=365.0, note="a yearly total typed in")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_band(band: Band, local: datetime) -> bool:
    weekend = local.weekday() >= 5
    if band.days == "weekdays" and weekend:
        return False
    if band.days == "weekends" and not weekend:
        return False
    now = local.hour * 60 + local.minute
    start, end = _minutes(band.start), _minutes(band.end)
    return start <= now < end if start < end else now >= start or now < end


def rate_at(tariff: Tariff, moment: datetime) -> Rate:
    """The rate in force at a moment (UTC): the first banded rate that covers it, else the one with no bands."""
    local = clock.to_local(moment)
    fallback: Rate | None = None
    for r in tariff.rates:
        if not r.bands:
            fallback = r
        elif any(in_band(b, local) for b in r.bands):
            return r
    if fallback is None:  # the model refuses this shape; kept so a bad record cannot take the page down
        raise Unpriceable("the tariff has no rate for the other hours")
    return fallback


def _vat(tariff: Tariff, vat_rate: float) -> float:
    return 1.0 if tariff.includes_vat else 1.0 + vat_rate


def price(tariff: Tariff, usage: Usage, *, vat_rate: float) -> Quote:
    """A year of this use on this tariff (readings are scaled up or down to a year)."""
    if usage.fuel != tariff.fuel:
        raise Unpriceable("a different fuel")
    total = usage.total_kwh()
    if total <= 0:
        raise Unpriceable("no use to price")
    notes: list[str] = []
    factor = 1.0
    if usage.has_intervals:
        if usage.days < MIN_DAYS:
            notes.append(f"only {usage.days:.0f} days of readings: the yearly figure is a rough guess")
        factor = 365.0 / usage.days if usage.days > 0 else 1.0
        if abs(factor - 1.0) > 0.02:
            notes.append(f"{usage.days:.0f} days of readings scaled to a year")
        kwh_by: dict[int, float] = {}
        for t, k in usage.intervals:
            r = rate_at(tariff, t)
            kwh_by[id(r)] = kwh_by.get(id(r), 0.0) + k
        shares = [(r, kwh_by.get(id(r), 0.0) * factor) for r in tariff.rates]
    else:
        if len(tariff.rates) == 1:
            shares = [(tariff.rates[0], total)]
        elif tariff.meter == "economy7":
            share = usage.off_peak_share if usage.off_peak_share is not None else DEFAULT_OFF_PEAK_SHARE
            cheap = min(tariff.rates, key=lambda r: r.pence_per_kwh)
            other = next(r for r in tariff.rates if r is not cheap)
            shares = [(cheap, total * share), (other, total * (1 - share))]
            if usage.off_peak_share is None:
                notes.append(
                    f"no half-hourly readings: {DEFAULT_OFF_PEAK_SHARE:.0%} of use assumed in the cheaper hours"
                )
            else:
                notes.append(f"{share:.0%} of use taken to be in the cheaper hours, as you said")
        else:
            raise Unpriceable("needs half-hourly readings to price the time-of-day rates")
    vat = _vat(tariff, vat_rate)
    lines = [Line(r.label or "all hours", k, r.pence_per_kwh * vat, k * r.pence_per_kwh * vat / 100) for r, k in shares]
    energy = sum(ln.pounds for ln in lines)
    standing = tariff.standing_charge_p_day * 365 * vat / 100
    if not tariff.includes_vat:
        notes.append("published without VAT: VAT added")
    return Quote(tariff, energy + standing, energy, standing, lines, notes)


# ---- who can have a tariff ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Home:
    region: str
    payment: str = "direct_debit"
    smart_meter: bool = True  # half-hourly readings (needed for time-of-day tariffs)
    economy7: bool = False  # a two-rate meter (needed for an Economy 7 tariff)


EXPORT = re.compile(r"\b(export|outgoing)\b", re.IGNORECASE)


def eligible(tariff: Tariff, home: Home, today: datetime | None = None) -> str | None:
    """Why this home cannot have the tariff, or None when it can (eligibility in words is shown, not judged)."""
    if EXPORT.search(tariff.name):
        return "an export tariff: it pays for electricity sent out, it does not supply you"
    if tariff.standing_charge_p_day == 0 and all(r.pence_per_kwh == 0 for r in tariff.rates):
        return "free: it comes with a home or equipment bought from the supplier"
    if tariff.region and tariff.region != home.region:
        return "a different region"
    if tariff.payment != home.payment:
        return "a different payment method"
    if tariff.meter == "economy7" and not home.economy7:
        return "needs an Economy 7 meter"
    if tariff.meter == "multi" and not home.smart_meter:
        return "needs a smart meter"
    if tariff.kind in ("time_of_use", "tracker") and not home.smart_meter:
        return "needs a smart meter"
    today = today or clock.now()
    if tariff.valid_to and tariff.valid_to < today.date():
        return "no longer on sale"
    if tariff.valid_from and tariff.valid_from > today.date():
        return "not on sale yet"
    return None


# ---- ranking --------------------------------------------------------------------------------------------------------


@dataclass
class Ranked:
    fuel: Fuel
    quotes: list[Quote]
    skipped: list[tuple[Tariff, str]]
    current: Quote | None = None


@dataclass
class Bundle:
    electricity: Quote | None
    gas: Quote | None
    annual_pounds: float
    same_supplier: bool


@dataclass
class Comparison:
    by_fuel: dict[Fuel, Ranked]
    bundles: list[Bundle]
    current_pounds: float | None
    assumptions: list[str]


def rank(tariffs: list[Tariff], usage: Usage, home: Home, *, vat_rate: float, current: Tariff | None = None) -> Ranked:
    quotes: list[Quote] = []
    skipped: list[tuple[Tariff, str]] = []
    for t in tariffs:
        if t.fuel != usage.fuel:
            continue
        if current is not None and t.id == current.id:
            continue
        why = eligible(t, home)
        if why:
            skipped.append((t, why))
            continue
        try:
            quotes.append(price(t, usage, vat_rate=vat_rate))
        except Unpriceable as exc:
            skipped.append((t, str(exc)))
    quotes.sort(key=lambda q: q.annual_pounds)
    cur: Quote | None = None
    if current is not None:
        try:
            cur = price(current, usage, vat_rate=vat_rate)
        except Unpriceable as exc:
            skipped.append((current, f"your current tariff: {exc}"))
    return Ranked(usage.fuel, quotes, skipped, cur)


def _pair_ok(e: Quote, g: Quote) -> bool:
    if e.tariff.requires_dual_fuel or g.tariff.requires_dual_fuel:
        return e.tariff.supplier.lower() == g.tariff.supplier.lower()
    return True


def compare(
    tariffs: list[Tariff],
    usages: dict[Fuel, Usage],
    home: Home,
    *,
    vat_rate: float,
    current: dict[Fuel, Tariff] | None = None,
    top: int = 10,
) -> Comparison:
    current = current or {}
    ranked = {f: rank(tariffs, u, home, vat_rate=vat_rate, current=current.get(f)) for f, u in usages.items()}
    assumptions: list[str] = []
    for u in usages.values():
        if u.note:
            assumptions.append(f"{u.fuel}: {u.note}")
    e = ranked.get("electricity")
    g = ranked.get("gas")
    bundles: list[Bundle] = []
    if e and g:
        for qe in e.quotes[:25]:
            for qg in g.quotes[:25]:
                if _pair_ok(qe, qg):
                    same = qe.tariff.supplier.lower() == qg.tariff.supplier.lower()
                    bundles.append(Bundle(qe, qg, qe.annual_pounds + qg.annual_pounds, same))
    elif e:
        bundles = [Bundle(q, None, q.annual_pounds, True) for q in e.quotes[:25]]
    elif g:
        bundles = [Bundle(None, q, q.annual_pounds, True) for q in g.quotes[:25]]
    bundles.sort(key=lambda b: b.annual_pounds)
    cur = [r.current.annual_pounds for r in ranked.values() if r.current is not None]
    have_all = all(ranked[f].current is not None for f in ranked) if current else False
    current_total = sum(cur) if cur and have_all else None
    return Comparison(ranked, bundles[:top], current_total, assumptions)
