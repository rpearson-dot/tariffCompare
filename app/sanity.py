"""Checks on a tariff that was read from a picture or typed, for the slips that change an answer: pence taken for pounds,
VAT on or off, day and night swapped, a region not picked. Nothing here rejects a tariff; it says what to look at again."""

from __future__ import annotations

from dataclasses import dataclass

from app.model import TariffIn

# Plausible UK domestic prices including VAT, in pence. A figure outside is likely a slip, not a fact.
UNIT = {"electricity": (8.0, 80.0), "gas": (2.0, 25.0)}
STANDING = {"electricity": (10.0, 120.0), "gas": (8.0, 90.0)}


@dataclass(frozen=True)
class Warning_:
    field: str
    level: str  # "check" (probably wrong) or "note" (worth a glance)
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"field": self.field, "level": self.level, "message": self.message}


def check(t: TariffIn, vat_rate: float = 0.05) -> list[Warning_]:
    out: list[Warning_] = []
    vat = 1.0 if t.includes_vat else 1.0 + vat_rate
    lo, hi = UNIT[t.fuel]
    for i, r in enumerate(t.rates):
        shown = r.pence_per_kwh * vat
        where = f"rates[{i}]"
        if 0 < r.pence_per_kwh < 1.0:
            out.append(Warning_(where, "check", f"{r.pence_per_kwh} looks like pounds, not pence per kWh"))
        elif shown < lo or shown > hi:
            out.append(
                Warning_(
                    where, "check", f"{shown:.2f}p per kWh with VAT is outside the usual {lo:g} to {hi:g}p for {t.fuel}"
                )
            )
    slo, shi = STANDING[t.fuel]
    sc = t.standing_charge_p_day * vat
    if t.standing_charge_p_day == 0:
        out.append(Warning_("standing_charge_p_day", "check", "no standing charge: most tariffs have one"))
    elif 0 < t.standing_charge_p_day < 1.0:
        out.append(Warning_("standing_charge_p_day", "check", "looks like pounds a day, not pence"))
    elif sc < slo or sc > shi:
        out.append(
            Warning_(
                "standing_charge_p_day",
                "check",
                f"{sc:.2f}p a day with VAT is outside the usual {slo:g} to {shi:g}p for {t.fuel}",
            )
        )
    if t.meter == "economy7":
        by_bands = sorted(t.rates, key=lambda r: r.pence_per_kwh)
        night = next((r for r in t.rates if r.bands), None)
        if night is not None and night is not by_bands[0]:
            out.append(
                Warning_(
                    "rates", "check", "the rate with night hours is not the cheaper one: day and night may be swapped"
                )
            )
        if night is None:
            out.append(
                Warning_("rates", "note", "no hours given for the night rate: they are needed to price it on real use")
            )
    if t.meter == "multi" and not all(r.bands for r in t.rates if r is not _default(t)):
        out.append(Warning_("rates", "check", "a rate has no hours given"))
    if not t.region:
        out.append(Warning_("region", "note", "no region given: this will be used for every region"))
    if t.kind == "fixed" and not t.term_months:
        out.append(Warning_("term_months", "note", "a fixed tariff with no length given"))
    if t.kind == "fixed" and not t.valid_to and not t.term_months:
        out.append(Warning_("valid_to", "note", "no end date or length: when does the price change?"))
    if t.exit_fee_gbp == 0 and t.kind == "fixed":
        out.append(Warning_("exit_fee_gbp", "note", "no exit fee given on a fixed tariff"))
    return out


def _default(t: TariffIn):  # the rate with no bands
    return next((r for r in t.rates if not r.bands), None)
