"""What a tariff is. One record is one option a supplier sells for one fuel, one payment method and one region:
a supplier has many (fixed for 12 months, fixed for 24, variable, an Economy 7 version, an electric-car one), and each
is its own record so they can be compared one against another.

The same shape is the file and API format (docs/tariff-api.md): bump SCHEMA_VERSION when a field changes meaning."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 1

Fuel = Literal["electricity", "gas"]
Kind = Literal["fixed", "variable", "tracker", "time_of_use"]
# single: one rate all day. economy7: a day and a night rate. multi: three or more rates by time of day.
Meter = Literal["single", "economy7", "multi"]
Payment = Literal["direct_debit", "standard_credit", "prepayment"]
Days = Literal["all", "weekdays", "weekends"]
SourceKind = Literal["octopus_api", "screenshot", "pdf", "text", "typed", "import"]

# The fourteen electricity distribution regions (Ofgem's GSP groups), as Octopus letters them
REGIONS = {
    "A": "Eastern England", "B": "East Midlands", "C": "London", "D": "Merseyside and North Wales",
    "E": "West Midlands", "F": "North East England", "G": "North West England", "H": "Southern England",
    "J": "South East England", "K": "South Wales", "L": "South West England", "M": "Yorkshire",
    "N": "South Scotland", "P": "North Scotland",
}  # fmt: skip

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class Band(BaseModel):
    """A stretch of the wall-clock day. It may run past midnight (22:00 to 07:00)."""

    model_config = ConfigDict(extra="forbid")

    start: str
    end: str
    days: Days = "all"

    @field_validator("start", "end")
    @classmethod
    def _clock(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("a time of day written HH:MM, 24-hour")
        return v

    @model_validator(mode="after")
    def _not_empty(self) -> Band:
        if self.start == self.end:
            raise ValueError("a band that starts and ends at the same time")
        return self


class Rate(BaseModel):
    """A price per kWh, in pence, for some hours of the day. No bands means all the other hours."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field("", max_length=40)
    pence_per_kwh: float = Field(ge=0, le=1000)
    bands: list[Band] = Field(default_factory=list, max_length=12)


class Source(BaseModel):
    """Where a figure came from, so it can be checked: the way it got in, the page or file, and when."""

    model_config = ConfigDict(extra="forbid")

    kind: SourceKind = "typed"
    note: str = Field("", max_length=300)
    url: str = Field("", max_length=500)
    read_at: datetime | None = None


class TariffIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=120)
    fuel: Fuel
    kind: Kind = "fixed"
    meter: Meter = "single"
    payment: Payment = "direct_debit"
    # One distribution region, or "" for a price that is the same everywhere
    region: str = ""
    rates: list[Rate] = Field(min_length=1, max_length=6)
    standing_charge_p_day: float = Field(ge=0, le=1000)
    includes_vat: bool
    exit_fee_gbp: float = Field(0, ge=0, le=1000)
    term_months: int | None = Field(None, ge=1, le=120)
    valid_from: date | None = None
    valid_to: date | None = None
    # Sold only with the same supplier's other fuel
    requires_dual_fuel: bool = False
    # Who can have it, in words, when not everyone can ("existing customers", "needs an electric car")
    eligibility: str = Field("", max_length=200)
    # The supplier's own code for it where it has one (Octopus: E-1R-VAR-22-11-01-C)
    code: str = Field("", max_length=80)
    source: Source = Field(default_factory=Source)
    notes: str = Field("", max_length=500)

    @field_validator("supplier", "name")
    @classmethod
    def _trim(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("region")
    @classmethod
    def _region(cls, v: str) -> str:
        v = v.strip().upper()
        if v and v not in REGIONS:
            raise ValueError("one of " + ", ".join(REGIONS) + " or empty")
        return v

    @model_validator(mode="after")
    def _shape(self) -> TariffIn:
        plain = [r for r in self.rates if not r.bands]
        banded = [r for r in self.rates if r.bands]
        if len(self.rates) == 1:
            if banded:
                raise ValueError("one rate must cover all hours: leave its bands empty")
        elif len(plain) != 1:
            raise ValueError("with several rates, exactly one has no bands (the other hours)")
        if self.meter == "single" and len(self.rates) != 1:
            raise ValueError("a single-rate tariff has one rate")
        if self.meter == "economy7" and len(self.rates) != 2:
            raise ValueError("an Economy 7 tariff has a day and a night rate")
        if self.meter == "multi" and len(self.rates) < 3:
            raise ValueError("a multi-rate tariff has three or more rates")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to is before valid_from")
        if self.fuel == "gas" and self.meter != "single":
            raise ValueError("gas has one rate")
        return self


class Tariff(TariffIn):
    id: int
    created_at: datetime
    updated_at: datetime


def identity(t: TariffIn) -> tuple[str, str, str, str, str, str]:
    """What makes two records the same offer: saving it again replaces the old one."""
    return (t.supplier.lower(), t.name.lower(), t.fuel, t.payment, t.region, t.meter)
