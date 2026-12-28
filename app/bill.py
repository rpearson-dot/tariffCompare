"""Your energy bill, read without a model: the comparison QR code every supplier prints on it, and its "About your tariff"
boxes, whose wording Ofgem prescribes.

The QR code (one per fuel) is a line of comma-separated fields, as the supply licence lists them:

    postcode, electricity supplier/gas supplier, electricity tariff, gas tariff, electricity payment method,
    gas payment method, MPAN (its 13-digit core), MPRN, electricity kWh a year, gas kWh a year, period (ddmmyyyy-ddmmyyyy)

e.g. "B1 1AA,EDF ()/,Standard Variable,,Varying,,1412345678901,,2701,,19112026-19112027". A supplier is written
"Brand (Registered name)". The region comes from the MPAN: its first two digits are the distribution area.

Nothing read here is kept: the postcode and meter numbers go back to the page, and the bill's tariffs are compared
against without being saved (the bill may be another house's, and its tariffs are not offers).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# The MPAN core's first two digits (the distributor) to the region letter (Ofgem's GSP group)
DISTRIBUTOR = {"10": "A", "11": "B", "12": "C", "13": "D", "14": "E", "15": "F", "16": "G", "17": "P", "18": "N", "19": "J",
               "20": "H", "21": "K", "22": "L", "23": "M"}  # fmt: skip
MOST_PAGES = 8
FIELDS = ("postcode", "supplier", "tariff_e", "tariff_g", "pay_e", "pay_g", "mpan", "mprn", "kwh_e", "kwh_g", "period")


class BillError(Exception):
    pass


@dataclass
class Bill:
    postcode: str = ""
    region: str = ""
    supplier: str = ""
    fuels: dict[str, dict[str, Any]] = field(
        default_factory=dict
    )  # electricity / gas: tariff, payment, kwh, meter, ...
    period: str = ""
    codes: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"postcode": self.postcode, "region": self.region, "supplier": self.supplier, "fuels": self.fuels,
                "period": self.period, "codes": self.codes, "warnings": self.warnings}  # fmt: skip


def _brand(s: str) -> str:
    """'EDF (EDF Energy Customers Ltd)' -> 'EDF'."""
    return re.sub(r"\s*\(.*?\)\s*$", "", s or "").strip()


def parse_code(text: str) -> dict[str, str] | None:
    """One QR code's fields, or None if it is not a bill's comparison code."""
    parts = [p.strip() for p in (text or "").strip().split(",")]
    if len(parts) != len(FIELDS) or not re.match(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", parts[0].upper()):
        return None
    return dict(zip(FIELDS, parts, strict=True))


def _kwh(s: str) -> float | None:
    try:
        v = float(s.replace(",", ""))
    except ValueError:
        return None
    return v if 0 < v < 1_000_000 else None


def from_codes(texts: list[str]) -> Bill:
    """What the bill's codes say: one code for each fuel (or one for both)."""
    b = Bill()
    for t in texts:
        c = parse_code(t)
        if c is None:
            continue
        b.codes += 1
        b.postcode = b.postcode or c["postcode"].upper()
        b.period = b.period or c["period"]
        sup_e, _, sup_g = c["supplier"].partition("/")
        for fuel, tariff, pay, meter, kwh, sup in (
            ("electricity", c["tariff_e"], c["pay_e"], c["mpan"], c["kwh_e"], sup_e),
            ("gas", c["tariff_g"], c["pay_g"], c["mprn"], c["kwh_g"], sup_g),
        ):
            if not (tariff or meter or kwh):
                continue
            f = b.fuels.setdefault(fuel, {})
            f.update({k: v for k, v in (("tariff", tariff), ("payment_said", pay), ("meter_number", meter)) if v})
            if _kwh(kwh):
                f["kwh"] = _kwh(kwh)
            b.supplier = b.supplier or _brand(sup)
        mpan = re.sub(r"\D", "", c["mpan"])
        if len(mpan) >= 13:
            b.region = DISTRIBUTOR.get(mpan[-13:][:2], b.region)
    return b


_PAY = (("non-direct debit", "standard_credit"), ("on receipt", "standard_credit"), ("cash", "standard_credit"),
        ("cheque", "standard_credit"), ("prepay", "prepayment"), ("pay as you go", "prepayment"), ("direct debit", "direct_debit"))  # fmt: skip


def payment_of(s: str) -> str | None:
    s = (s or "").lower()
    return next((v for k, v in _PAY if k in s), None)


def _num(s: str | None) -> float | None:
    try:
        return float(s) if s is not None else None
    except ValueError:
        return None


def from_text(text: str) -> dict[str, dict[str, Any]]:
    """The "About your tariff" boxes: for each fuel its tariff name, product type, payment method, unit rate (or day and
    night rates), standing charge, exit fee, and whether its prices include VAT."""
    out: dict[str, dict[str, Any]] = {}
    t = re.sub(r"[ \t]+", " ", (text or "").replace("\r", ""))
    starts = [(m.start(), "electricity" if m.group(1).lower().startswith("elec") else "gas")
              for m in re.finditer(r"\b(Electricity|Gas) tariff name\b", t, re.IGNORECASE)]  # fmt: skip
    for n, (at, fuel) in enumerate(starts):
        box = t[at : starts[n + 1][0] if n + 1 < len(starts) else at + 1500]
        f: dict[str, Any] = {}

        def grab(label: str, box: str = box) -> str | None:
            m = re.search(rf"{label}\s*:?\s*\n?\s*([^\n]+)", box, re.IGNORECASE)
            return m.group(1).strip() if m else None

        f["tariff"] = grab(r"tariff name") or ""
        f["product_type"] = (grab(r"Product type") or "").lower()
        f["payment_said"] = grab(r"Payment method") or ""
        unit = re.search(r"Unit rate\s*:?\s*([\d.]+)\s*p", box, re.IGNORECASE)
        day = re.search(r"Day (?:unit )?rate\s*:?\s*([\d.]+)\s*p", box, re.IGNORECASE)
        night = re.search(r"Night (?:unit )?rate\s*:?\s*([\d.]+)\s*p", box, re.IGNORECASE)
        sc = re.search(r"Standing charge\s*:?\s*([\d.]+)\s*p\s*/?\s*(?:per\s*)?day", box, re.IGNORECASE)
        exitfee = re.search(r"exit fee[^£\n]*\n?[^£\n]*?£\s*([\d.]+)", box, re.IGNORECASE)
        if unit:
            f["unit_p"] = _num(unit.group(1))
        if day and night:
            f["day_p"], f["night_p"] = _num(day.group(1)), _num(night.group(1))
        if sc:
            f["standing_p"] = _num(sc.group(1))
        f["exit_fee_gbp"] = _num(exitfee.group(1)) if exitfee else 0.0
        kwh = re.search(r"(?:Estimated )?annual usage\*?\s*:?\s*([\d,]+)\s*kWh", box, re.IGNORECASE)
        if kwh:
            f["kwh"] = _num(kwh.group(1).replace(",", ""))
        out.setdefault(fuel, f)
    out["_vat"] = {
        "included": not re.search(r"(?:do not|don't|exclude|excluding)\s+(?:include\s+)?VAT", t, re.IGNORECASE)
    }
    return out


def read(data: bytes) -> tuple[list[str], str]:
    """The QR codes on a bill's PDF (each page drawn at 300 dpi and looked over), and its text."""
    import pypdfium2 as pdfium
    import zxingcpp

    if data[:5] != b"%PDF-":
        raise BillError(
            "give the bill's PDF (a photo of its QR code: paste the code's text, as your phone's camera shows it)"
        )
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise BillError("that PDF could not be opened") from exc
    codes: list[str] = []
    words: list[str] = []
    try:
        for n in range(min(len(pdf), MOST_PAGES)):
            page = pdf[n]
            words.append(page.get_textpage().get_text_range())
            grey = page.render(scale=300 / 72, grayscale=True).to_numpy()
            codes += [g.text for g in zxingcpp.read_barcodes(grey, formats=zxingcpp.BarcodeFormat.QRCode) if g.text]
    finally:
        pdf.close()
    return codes, "\n".join(words)


def bill(data: bytes | None = None, text: str = "") -> Bill:
    """A bill as a file (PDF, photo, screenshot) or the text of its QR codes (one a line) and the rest pasted."""
    codes, words = read(data) if data else ([], "")
    codes += [line for line in text.splitlines() if parse_code(line)]
    words = words + "\n" + text
    b = from_codes(codes)
    boxes = from_text(words)
    vat = boxes.pop("_vat")["included"]
    for fuel, f in boxes.items():
        mine = b.fuels.setdefault(fuel, {})
        for k, v in f.items():
            if v not in (None, "") and (
                k != "kwh" or "kwh" not in mine
            ):  # the boxes' words over the code's (its payment says "Varying")
                mine[k] = v
        mine["includes_vat"] = vat
    for f in b.fuels.values():
        f["payment"] = payment_of(f.get("payment_said", ""))
        if "day_p" in f:
            f["meter"] = "economy7"
        f.setdefault("meter", "single")
    if not b.codes:
        b.warnings.append(
            "No comparison QR code was found: the yearly use and region come from the bill's words, if at all."
        )
    if not b.region:
        b.warnings.append("The region could not be told from the bill: choose it.")
    for fuel, f in b.fuels.items():
        if not f.get("unit_p") and not f.get("day_p"):
            b.warnings.append(
                f"The {fuel} prices were not found: give the bill's PDF (a QR code carries no prices), "
                "or add the tariff on the Add page."
            )
        elif not f.get("payment"):
            b.warnings.append(f"How the {fuel} is paid for could not be told from the bill: check it.")
    return b


def tariffs(b: Bill) -> list[dict[str, Any]]:
    """The bill's tariffs (TariffIn's shape), to compare against as what that house is on now: given in full to /compare,
    never saved, as the bill may be another house's."""
    out = []
    for fuel, f in b.fuels.items():
        if not f.get("unit_p") and not f.get("day_p"):
            continue
        if f.get("meter") == "economy7":
            rates = [{"label": "Night", "pence_per_kwh": f["night_p"], "bands": [{"start": "00:30", "end": "07:30"}]},
                     {"label": "Day", "pence_per_kwh": f["day_p"], "bands": []}]  # fmt: skip
        else:
            rates = [{"label": "", "pence_per_kwh": f["unit_p"], "bands": []}]
        kind = "fixed" if "fixed" in f.get("product_type", "") else "variable"
        out.append({"supplier": b.supplier or "Your supplier", "name": f.get("tariff") or "Your tariff", "fuel": fuel, "kind": kind,
                    "meter": f.get("meter", "single"), "payment": f.get("payment") or "direct_debit", "region": b.region,
                    "rates": rates, "standing_charge_p_day": f.get("standing_p") or 0.0, "includes_vat": bool(f.get("includes_vat")),
                    "exit_fee_gbp": f.get("exit_fee_gbp") or 0.0, "source": {"kind": "pdf", "note": "read from your bill"}})  # fmt: skip
    return out
