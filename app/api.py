"""The HTTP API (docs/tariff-api.md for the tariff format). Everything here needs the token."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from app import bill as bills
from app import extract, octopus, sanity, store, updates, usage
from app.auth import require_token
from app.config import get_settings, version
from app.model import REGIONS, SCHEMA_VERSION, Fuel, Tariff, TariffIn
from app.pricing import Comparison, Home, Quote, Unpriceable, compare, usage_from_annual, usage_from_readings

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_token)])


def _summary(t: Tariff) -> dict[str, Any]:
    return {
        "id": t.id, "supplier": t.supplier, "name": t.name, "fuel": t.fuel, "kind": t.kind, "meter": t.meter,
        "payment": t.payment, "region": t.region, "exit_fee_gbp": t.exit_fee_gbp, "term_months": t.term_months,
        "eligibility": t.eligibility, "requires_dual_fuel": t.requires_dual_fuel, "source": t.source.kind,
    }  # fmt: skip


@router.get("/info")
async def info() -> dict[str, Any]:
    s = get_settings()
    return {
        "version": version(),
        "schema_version": SCHEMA_VERSION,
        "reader": bool(s.anthropic_api_key.get_secret_value()),
        "regions": REGIONS,
        "vat_rate": s.vat_rate,
        "update": await updates.check(),
    }


# ---- tariffs --------------------------------------------------------------------------------------------------------


class Saved(BaseModel):
    tariff: dict[str, Any]
    new: bool
    warnings: list[dict[str, str]]


def _save(t: TariffIn) -> Saved:
    saved, new = store.save(t)
    return Saved(
        tariff=saved.model_dump(mode="json"),
        new=new,
        warnings=[w.as_dict() for w in sanity.check(t, get_settings().vat_rate)],
    )


@router.get("/tariffs")
def list_tariffs(
    supplier: str | None = None,
    fuel: Fuel | None = None,
    region: str | None = Query(None, max_length=1),
    payment: str | None = None,
) -> dict[str, Any]:
    ts = store.list_tariffs(supplier=supplier, fuel=fuel, region=region, payment=payment)
    return {"schema_version": SCHEMA_VERSION, "tariffs": [t.model_dump(mode="json") for t in ts]}


@router.get("/suppliers")
def suppliers() -> list[str]:
    return store.suppliers()


@router.post("/tariffs")
def add_tariff(t: TariffIn) -> Saved:
    return _save(t)


class Bulk(BaseModel):
    tariffs: list[TariffIn] = Field(max_length=2000)


@router.post("/tariffs/bulk")
def add_many(b: Bulk) -> dict[str, Any]:
    results = [_save(t) for t in b.tariffs]
    return {
        "saved": len(results),
        "new": sum(1 for r in results if r.new),
        "warnings": sum(len(r.warnings) for r in results),
    }


@router.put("/tariffs/{tariff_id}")
def change_tariff(tariff_id: int, t: TariffIn) -> dict[str, Any]:
    try:
        out = store.replace(tariff_id, t)
    except store.StoreError as exc:
        raise HTTPException(409, str(exc)) from exc
    if out is None:
        raise HTTPException(404, "no such tariff")
    return out.model_dump(mode="json")


@router.delete("/tariffs/{tariff_id}")
def delete_tariff(tariff_id: int) -> dict[str, bool]:
    if not store.delete(tariff_id):
        raise HTTPException(404, "no such tariff")
    return {"deleted": True}


@router.get("/export")
def export() -> dict[str, object]:
    return store.export_all()


class Envelope(BaseModel):
    schema_version: int
    tariffs: list[dict[str, Any]] = Field(max_length=5000)


@router.post("/import")
def import_file(env: Envelope) -> dict[str, Any]:
    if env.schema_version > SCHEMA_VERSION:
        raise HTTPException(422, f"that file is format {env.schema_version}; this version reads up to {SCHEMA_VERSION}")
    ok, bad = 0, []
    for i, raw in enumerate(env.tariffs):
        raw = {k: v for k, v in raw.items() if k not in ("id", "created_at", "updated_at")}
        try:
            store.save(TariffIn.model_validate(raw))
            ok += 1
        except ValidationError as exc:
            bad.append(
                {
                    "index": i,
                    "error": "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())[:300],
                }
            )
    return {"imported": ok, "refused": bad}


# ---- reading a tariff from a picture --------------------------------------------------------------------------------


@router.post("/extract")
async def read_tariffs(
    file: UploadFile | None = File(None), text: str = Form(""), hint: str = Form("")
) -> dict[str, Any]:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1) if file is not None else None
    if data is not None and len(data) > limit:
        raise HTTPException(413, f"that file is over {get_settings().max_upload_mb} MB")
    try:
        drafts = await extract.read(data or None, text.strip() or None, hint.strip())
    except extract.ReaderError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"drafts": [d.as_dict() for d in drafts]}


@router.post("/bill")
async def read_bill(file: UploadFile | None = File(None), text: str = Form("")) -> dict[str, Any]:
    """Your bill (its PDF, or its QR codes' text pasted): its region, yearly use and payment method for the comparison, and
    its tariffs, to compare against (POST /compare with current_tariffs). Nothing is kept."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1) if file is not None else None
    if data is not None and len(data) > limit:
        raise HTTPException(413, f"that file is over {get_settings().max_upload_mb} MB")
    if not data and not text.strip():
        raise HTTPException(422, "give the bill: its PDF, a photo of its QR code, or the codes' text")
    try:
        b = await run_in_threadpool(bills.bill, data or None, text[:20_000])
    except bills.BillError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not b.fuels:
        raise HTTPException(422, "no comparison QR code or tariff details were found on that")
    return {"bill": b.as_dict(), "tariffs": bills.tariffs(b)}


@router.post("/extract/check")
def check_draft(t: TariffIn) -> dict[str, Any]:
    """The warnings for a tariff as it now stands (the review screen asks after each edit)."""
    return {"warnings": [w.as_dict() for w in sanity.check(t, get_settings().vat_rate)]}


# ---- Octopus --------------------------------------------------------------------------------------------------------


class ImportRegion(BaseModel):
    region: str = Field(min_length=1, max_length=1)


@router.post("/octopus/import")
async def octopus_import(b: ImportRegion) -> dict[str, Any]:
    try:
        tariffs, skipped = await octopus.import_region(b.region.upper())
    except octopus.OctopusError as exc:
        raise HTTPException(422, str(exc)) from exc
    results = await run_in_threadpool(lambda: [store.save(t) for t in tariffs])
    return {"saved": len(results), "new": sum(1 for _t, new in results if new), "skipped": skipped}


class AccountIn(BaseModel):
    account: str = Field(max_length=20)
    api_key: str = Field(min_length=8, max_length=80, repr=False)
    days: int = Field(365, ge=14, le=730)


@router.post("/octopus/account")
async def octopus_account(b: AccountIn) -> dict[str, Any]:
    """Read an account's meters and a year of use, keep the readings in memory for a short while, and forget the key."""
    try:
        meters = await octopus.account_meters(b.account, b.api_key)
        usages: dict[Fuel, Any] = {}
        codes: dict[Fuel, str] = {}
        smart = False
        region = ""
        problems: list[str] = []
        for fuel in ("electricity", "gas"):
            for m in (x for x in meters if x.fuel == fuel):
                try:
                    rows = await octopus.consumption(m, b.api_key, days=b.days)
                except octopus.OctopusError as exc:
                    problems.append(f"{fuel} meter: {exc}")
                    continue
                note = (
                    "gas readings converted from cubic metres to kWh"
                    if fuel == "gas" and m.smart
                    else "read from the account"
                )
                usages[fuel] = usage_from_readings(fuel, rows, note)  # type: ignore[arg-type]
                codes[fuel] = m.tariff_code  # type: ignore[index]
                smart = smart or m.smart
                region = region or m.region
                break
    except octopus.OctopusError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not usages:
        raise HTTPException(422, "no readings could be read: " + "; ".join(problems))
    sid = usage.put(usage.Session(usages, region, smart, codes))
    known = {f: _match_code(c) for f, c in codes.items()}
    return {
        "usage_id": sid,
        "region": region,
        "smart_meter": smart,
        "days": {f: round(u.days) for f, u in usages.items()},
        "kwh_a_year": {f: round(u.total_kwh() * 365 / u.days) if u.days else None for f, u in usages.items()},
        "tariff_codes": codes,
        "current_tariff_ids": known,
        "problems": problems,
    }


def _match_code(code: str) -> int | None:
    if not code:
        return None
    for t in store.list_tariffs():
        if t.code and t.code == code:
            return t.id
    return None


@router.delete("/usage/{usage_id}")
def forget_usage(usage_id: str) -> dict[str, bool]:
    return {"forgotten": usage.forget(usage_id)}


# ---- comparing ------------------------------------------------------------------------------------------------------


class Annual(BaseModel):
    kwh: float = Field(gt=0, le=200000)
    off_peak_share: float | None = Field(None, ge=0, le=1)


class CompareIn(BaseModel):
    usage_id: str | None = None
    annual: dict[Fuel, Annual] = Field(default_factory=dict)
    region: str = Field(min_length=1, max_length=1)
    payment: str = "direct_debit"
    smart_meter: bool | None = None
    economy7: bool = False
    current: dict[Fuel, int | None] = Field(default_factory=dict)
    # What you are on now given in full (a bill's tariffs): priced as yours and never saved, so another house's tariffs
    # do not join the list of offers
    current_tariffs: dict[Fuel, TariffIn] = Field(default_factory=dict)


def _quote(q: Quote, current: Quote | None) -> dict[str, Any]:
    out = {
        **_summary(q.tariff),
        "annual_pounds": round(q.annual_pounds, 2),
        "energy_pounds": round(q.energy_pounds, 2),
        "standing_pounds": round(q.standing_pounds, 2),
        "lines": [
            {
                "label": ln.label,
                "kwh": round(ln.kwh),
                "pence_per_kwh": round(ln.pence_per_kwh, 3),
                "pounds": round(ln.pounds, 2),
            }
            for ln in q.lines
        ],
        "assumptions": q.assumptions,
    }
    if current is not None:
        out["saving_pounds"] = round(current.annual_pounds - q.annual_pounds, 2)
    return out


def _render(c: Comparison) -> dict[str, Any]:
    fuels: dict[str, Any] = {}
    for f, r in c.by_fuel.items():
        fuels[f] = {
            "current": _quote(r.current, None) if r.current else None,
            "quotes": [_quote(q, r.current) for q in r.quotes],
            "skipped": [{**_summary(t), "reason": why} for t, why in r.skipped],
        }
    cur = c.current_pounds
    bundles = []
    for b in c.bundles:
        parts = [x for x in (b.electricity, b.gas) if x is not None]
        bundles.append({
            "electricity": _summary(b.electricity.tariff) if b.electricity else None,
            "gas": _summary(b.gas.tariff) if b.gas else None,
            "annual_pounds": round(b.annual_pounds, 2),
            "same_supplier": b.same_supplier,
            "saving_pounds": round(cur - b.annual_pounds, 2) if cur is not None else None,
            "assumptions": sorted({a for p in parts for a in p.assumptions}),
        })  # fmt: skip
    return {
        "by_fuel": fuels,
        "bundles": bundles,
        "current_pounds": round(cur, 2) if cur is not None else None,
        "assumptions": c.assumptions,
    }


@router.post("/compare")
def compare_now(b: CompareIn) -> dict[str, Any]:
    usages: dict[Fuel, Any] = {}
    smart = b.smart_meter
    region = b.region.upper()
    if b.usage_id:
        sess = usage.get(b.usage_id)
        if sess is None:
            raise HTTPException(410, "those readings have been forgotten: fetch them again")
        usages.update(sess.usages)
        if smart is None:
            smart = sess.smart_meter
    for fuel, a in b.annual.items():
        usages[fuel] = usage_from_annual(fuel, a.kwh, a.off_peak_share)
    if not usages:
        raise HTTPException(422, "give a usage_id or a yearly total for at least one fuel")
    if region not in REGIONS:
        raise HTTPException(422, "a region letter, A to P")
    current: dict[Fuel, Tariff] = {}
    for fuel, tid in b.current.items():
        if tid is not None and fuel in usages:
            t = store.get(tid)
            if t is None or t.fuel != fuel:
                raise HTTPException(422, f"the current {fuel} tariff is not in the list")
            current[fuel] = t
    stamp = datetime.now(UTC)
    for n, (fuel, ti) in enumerate(b.current_tariffs.items(), 1):
        if fuel in usages:
            if ti.fuel != fuel:
                raise HTTPException(422, f"the current {fuel} tariff given is for {ti.fuel}")
            current[fuel] = Tariff(**ti.model_dump(), id=-n, created_at=stamp, updated_at=stamp)
    home = Home(
        region=region,
        payment=b.payment,
        smart_meter=bool(smart) if smart is not None else not b.annual,
        economy7=b.economy7,
    )
    tariffs = store.list_tariffs()
    try:
        result = compare(tariffs, usages, home, vat_rate=get_settings().vat_rate, current=current)
    except Unpriceable as exc:  # pragma: no cover - rank() turns these into a skipped line
        raise HTTPException(422, str(exc)) from exc
    return _render(result)
