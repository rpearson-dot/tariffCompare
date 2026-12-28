"""Octopus Energy's public API: the products on sale (no key), and one account's meters and readings (the account's own key).

The key is used for the calls made at that moment and then forgotten: it is never stored, logged or put in an error.
Time-of-day products (Go, Cosy, Flux and the like) publish their prices as half-hour slots; the bands are worked out from
a day of those slots. Prices that change every half hour (Agile) are not read here: they need a year of history to price."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app import clock
from app.config import get_settings
from app.model import Band, Rate, Source, TariffIn

PAGE = 25000
TIMEOUT = httpx.Timeout(30.0)
# Each Octopus electricity tariff code ends -<region letter>; "E-1R-VAR-22-11-01-C" is London
_REGION = re.compile(r"-([A-P])$")
PAYMENTS = {
    "direct_debit_monthly": "direct_debit",
    "direct_debit_quarterly": "direct_debit",
    "varying": "standard_credit",
    "porc": "standard_credit",
    "prepayment": "prepayment",
}


class OctopusError(Exception):
    """A message a person can read; never carries the key."""


@dataclass(frozen=True)
class Meter:
    fuel: str  # electricity or gas
    point: str  # MPAN or MPRN
    serial: str
    tariff_code: str
    region: str
    smart: bool = False


def region_of(code: str) -> str:
    m = _REGION.search(code or "")
    return m.group(1) if m else ""


def _client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=get_settings().octopus_base, timeout=TIMEOUT, transport=transport)


async def _get(
    c: httpx.AsyncClient, path: str, *, auth: tuple[str, str] | None = None, params: dict[str, Any] | None = None
) -> Any:
    try:
        r = await c.get(path, auth=auth, params=params)
    except httpx.HTTPError as exc:
        raise OctopusError(f"Octopus could not be reached ({type(exc).__name__})") from exc
    if r.status_code in (401, 403):
        raise OctopusError("Octopus refused the account number or key")
    if r.status_code == 404:
        raise OctopusError("Octopus has nothing there: check the account number")
    if r.status_code == 429:
        raise OctopusError("Octopus says too many requests: try again in a minute")
    if r.status_code >= 400:
        raise OctopusError(f"Octopus answered HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as exc:
        raise OctopusError("Octopus sent something that was not JSON") from exc


# ---- the account ----------------------------------------------------------------------------------------------------


async def account_meters(account: str, key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> list[Meter]:
    """The meters on an account's properties, each with the tariff it is on now."""
    if not re.fullmatch(r"A-[A-Z0-9]{6,12}", account.strip().upper()):
        raise OctopusError("an Octopus account number looks like A-1234ABCD")
    async with _client(transport) as c:
        data = await _get(c, f"/v1/accounts/{account.strip().upper()}/", auth=(key.strip(), ""))
    out: list[Meter] = []
    now = clock.now()
    for prop in data.get("properties", []):
        if prop.get("moved_out_at"):
            continue
        for fuel, field in (("electricity", "electricity_meter_points"), ("gas", "gas_meter_points")):
            for mp in prop.get(field, []):
                point = str(mp.get("mpan") or mp.get("mprn") or "")
                code = _current_code(mp.get("agreements", []), now)
                for m in mp.get("meters", []):
                    smart = bool(m.get("smart_meter") or m.get("is_smart") or m.get("smart_start_date"))
                    out.append(Meter(fuel, point, str(m.get("serial_number", "")), code, region_of(code), smart))
    if not out:
        raise OctopusError("that account has no meters Octopus can see")
    return out


def _current_code(agreements: list[dict[str, Any]], now: datetime) -> str:
    best = ""
    for a in agreements:
        start = _parse(a.get("valid_from")) or datetime.min.replace(tzinfo=UTC)
        end = _parse(a.get("valid_to"))
        if start <= now and (end is None or now < end):
            best = str(a.get("tariff_code", ""))
    return best


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def to_kwh_from_m3(m3: float) -> float:
    s = get_settings()
    return m3 * s.gas_volume_correction * s.gas_calorific_value / 3.6


async def consumption(
    m: Meter, key: str, *, days: int = 365, transport: httpx.AsyncBaseTransport | None = None
) -> list[tuple[datetime, float]]:
    """Half-hourly kWh for up to a year, oldest first. Gas that Octopus reports in cubic metres is converted."""
    end = clock.now().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    base = "electricity-meter-points" if m.fuel == "electricity" else "gas-meter-points"
    path = f"/v1/{base}/{m.point}/meters/{m.serial}/consumption/"
    params: dict[str, Any] | None = {
        "period_from": start.isoformat().replace("+00:00", "Z"),
        "period_to": end.isoformat().replace("+00:00", "Z"),
        "page_size": PAGE,
        "order_by": "period",
    }
    rows: list[tuple[datetime, float]] = []
    async with _client(transport) as c:
        pages = 0
        while path and pages < 40:
            data = await _get(c, path, auth=(key.strip(), ""), params=params)
            for r in data.get("results", []):
                t = _parse(r.get("interval_start"))
                if t is not None:
                    rows.append((t, float(r.get("consumption", 0.0))))
            nxt = data.get("next")
            path, params = (
                (
                    httpx.URL(nxt).raw_path.decode()
                    + (("?" + httpx.URL(nxt).query.decode()) if httpx.URL(nxt).query else "")
                )
                if nxt
                else "",
                None,
            )
            pages += 1
    if not rows:
        raise OctopusError(f"Octopus has no {m.fuel} readings for that meter in the last {days} days")
    if m.fuel == "gas" and _gas_in_m3(m):
        rows = [(t, to_kwh_from_m3(k)) for t, k in rows]
    return rows


def _gas_in_m3(m: Meter) -> bool:
    """A second-generation smart meter reports gas as volume; a first-generation one as kWh. When unsure, volume."""
    return bool(m.smart)


# ---- the products on sale -------------------------------------------------------------------------------------------


async def products(
    *, brand: str = "OCTOPUS_ENERGY", transport: httpx.AsyncBaseTransport | None = None
) -> list[dict[str, Any]]:
    """Domestic products on sale to new customers."""
    out: list[dict[str, Any]] = []
    async with _client(transport) as c:
        path: str | None = "/v1/products/"
        params: dict[str, Any] | None = {"brand": brand, "is_business": "false", "is_prepay": "false"}
        pages = 0
        while path and pages < 10:
            data = await _get(c, path, params=params)
            out += [
                p
                for p in data.get("results", [])
                if not p.get("available_to")
                and p.get("is_prepay") is not True
                and str(p.get("direction") or "IMPORT").upper() == "IMPORT"
            ]  # export tariffs pay you: not supply
            nxt = data.get("next")
            path, params = (
                (
                    httpx.URL(nxt).raw_path.decode()
                    + (("?" + httpx.URL(nxt).query.decode()) if httpx.URL(nxt).query else "")
                )
                if nxt
                else None,
                None,
            )
            pages += 1
    return out


async def import_region(
    region: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[list[TariffIn], list[str]]:
    """Every product on sale as tariffs for one region: those it can read, and a line for each it cannot."""
    if region not in "ABCDEFGHJKLMNP" or len(region) != 1:
        raise OctopusError("a region letter, A to P")
    tariffs: list[TariffIn] = []
    skipped: list[str] = []
    plist = await products(transport=transport)
    async with _client(transport) as c:
        for p in plist:
            try:
                detail = await _get(c, f"/v1/products/{p['code']}/")
            except OctopusError as exc:
                skipped.append(f"{p.get('display_name', p['code'])}: {exc}")
                continue
            for t in await _from_product(c, detail, region, skipped):
                tariffs.append(t)
    return tariffs, skipped


async def _from_product(c: httpx.AsyncClient, d: dict[str, Any], region: str, skipped: list[str]) -> list[TariffIn]:
    out: list[TariffIn] = []
    name = str(d.get("display_name") or d.get("full_name") or d.get("code"))
    full = str(d.get("full_name") or name)
    term = d.get("term")
    is_var = bool(d.get("is_variable"))
    kind = "variable" if is_var else "fixed"
    if d.get("is_tracker"):
        kind = "tracker"
    src = Source(
        kind="octopus_api",
        note=f"product {d.get('code')}",
        url=f"{get_settings().octopus_base}/v1/products/{d.get('code')}/",
        read_at=clock.now(),
    )
    spec = [
        ("electricity", "single", "single_register_electricity_tariffs"),
        ("electricity", "economy7", "dual_register_electricity_tariffs"),
        ("gas", "single", "single_register_gas_tariffs"),
    ]
    for fuel, meter, field in spec:
        by_region = (d.get(field) or {}).get(f"_{region}")
        if not by_region:
            continue
        for pay_key, rec in by_region.items():
            payment = PAYMENTS.get(pay_key)
            if payment is None or not isinstance(rec, dict):
                continue
            try:
                built = await _tariff(c, name, full, fuel, meter, kind, payment, region, rec, term, src, skipped)
            except (KeyError, ValueError, TypeError) as exc:
                skipped.append(f"{name} ({fuel}): {type(exc).__name__}")
                continue
            if built is not None:
                out.append(built)
    return out


async def _tariff(c: httpx.AsyncClient, name: str, full: str, fuel: str, meter: str, kind: str, payment: str, region: str,
                  rec: dict[str, Any], term: Any, src: Source, skipped: list[str]) -> TariffIn | None:  # fmt: skip
    notes = ""
    if meter == "economy7":
        rates = [Rate(label="day", pence_per_kwh=float(rec["day_unit_rate_inc_vat"])),
                 Rate(label="night", pence_per_kwh=float(rec["night_unit_rate_inc_vat"]), bands=_economy7_night())]  # fmt: skip
        notes = "The night hours are the usual 00:30 to 07:30; the meter sets the real ones."
    else:
        unit = rec.get("standard_unit_rate_inc_vat")
        if unit is not None:
            rates = [Rate(pence_per_kwh=float(unit))]
        else:
            found = await _tou_rates(c, rec)
            if found is None:
                skipped.append(f"{name} ({fuel}): its prices change through the day in a way this cannot read yet")
                return None
            rates, kind = found, "time_of_use"
            meter = "single" if len(rates) == 1 else ("economy7" if len(rates) == 2 else "multi")
    exit_fee = float(rec.get("exit_fees_inc_vat") or 0) / 100.0
    return TariffIn(
        supplier="Octopus Energy",
        name=full if len(full) <= 120 else name,
        fuel=fuel,  # type: ignore[arg-type]
        kind=kind,  # type: ignore[arg-type]
        meter=meter,  # type: ignore[arg-type]
        payment=payment,  # type: ignore[arg-type]
        region=region,
        rates=rates,
        standing_charge_p_day=float(rec["standing_charge_inc_vat"]),
        includes_vat=True,
        exit_fee_gbp=min(exit_fee, 1000.0),
        term_months=int(term) if term else None,
        code=str(rec.get("code", "")),
        source=src,
        notes=notes,
    )


def _economy7_night() -> list[Band]:
    """Economy 7's seven cheap hours are set by the meter, not the supplier: usually 00:30 to 07:30 on the wall clock."""
    return [Band(start="00:30", end="07:30")]


async def _tou_rates(c: httpx.AsyncClient, rec: dict[str, Any]) -> list[Rate] | None:
    """Bands for a time-of-day product from one day of its half-hour prices; None when the price keeps changing."""
    link = next((x.get("href") for x in rec.get("links", []) if x.get("rel") == "standard_unit_rates"), None)
    if not link:
        return None
    start = (clock.now() - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    u = httpx.URL(link)
    data = await _get(
        c,
        u.raw_path.decode(),
        params={
            "period_from": start.isoformat().replace("+00:00", "Z"),
            "period_to": (start + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "page_size": 100,
        },
    )
    slots = [
        (_parse(r["valid_from"]), float(r["value_inc_vat"])) for r in data.get("results", []) if r.get("valid_from")
    ]
    return bands_from_slots([(t, v) for t, v in slots if t is not None])


def bands_from_slots(slots: list[tuple[datetime, float]], *, most: int = 4) -> list[Rate] | None:
    """Group a day of half-hour prices into rates with hours. None when there are more than `most` different prices."""
    by_price: dict[float, list[int]] = defaultdict(list)
    for t, v in slots:
        local = clock.to_local(t)
        by_price[round(v, 4)].append(local.hour * 60 + local.minute)
    if not by_price or len(by_price) > most:
        return None
    if len(by_price) == 1:
        return [Rate(pence_per_kwh=next(iter(by_price)))]
    # the price used for the most half hours is "the other hours"; the rest get bands
    ordered = sorted(by_price.items(), key=lambda kv: -len(kv[1]))
    rates = [Rate(label="other hours", pence_per_kwh=ordered[0][0])]
    for price, mins in ordered[1:]:
        rates.append(Rate(label=f"{price:g}p hours", pence_per_kwh=price, bands=_runs(sorted(set(mins)))))
    return rates


def _runs(mins: list[int]) -> list[Band]:
    """Consecutive half-hour starts (minutes after midnight) as bands."""
    out: list[Band] = []
    i = 0
    while i < len(mins):
        j = i
        while j + 1 < len(mins) and mins[j + 1] == mins[j] + 30:
            j += 1
        out.append(Band(start=_hhmm(mins[i]), end=_hhmm((mins[j] + 30) % 1440)))
        i = j + 1
    return out


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"
