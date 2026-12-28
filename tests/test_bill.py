"""A bill read without a model: its comparison QR codes (made up here: no real address or meter) and its "About your
tariff" boxes, from a PDF built for the test."""

from __future__ import annotations

import zlib

import numpy as np
import pytest
import zxingcpp

from app import bill as B

ELEC = "B1 1AA,Brand ()/,Standard Variable,,Varying,,1412345678901,,2701,,19112026-19112027"
GAS = "B1 1AA,/Brand (),,Standard Variable,,Varying,,1234567890,,14814,19112026-19112027"
WORDS = """About your tariff
Prices do not include VAT unless otherwise noted
Electricity tariff name Standard Variable
Product type Variable
Payment method Non-Direct Debit
Unit rate 27.044p/kWh
Standing charge 65.994p/day
Price guaranteed until Not applicable
Early exit fee (including VAT) None
Estimated annual usage 2701 kWh
Gas tariff name Standard Variable
Product type Variable
Payment method Non-Direct Debit
Unit rate 7.929p/kWh
Standing charge 35.712p/day
Estimated annual usage* 14814 kWh"""


def _qr(text: str) -> np.ndarray:
    img = np.asarray(
        zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6, add_quiet_zones=True)
    )
    return img.squeeze().astype(np.uint8)


def pdf_of(lines: list[str], codes: list[str]) -> bytes:
    """A one-page PDF: the lines as text (Helvetica), then each code as a greyscale picture."""
    objs: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    names, draw = [], [b"BT /F1 10 Tf 40 800 Td 12 TL"]
    for line in lines:
        draw.append(b"(" + line.replace("(", "\\(").replace(")", "\\)").encode("latin-1") + b") Tj T*")
    draw.append(b"ET")
    for n, c in enumerate(codes):
        a = _qr(c)
        h, w = a.shape
        data = zlib.compress(a.tobytes())
        objs.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 "
                    b"/Filter /FlateDecode /Length %d >>\nstream\n" % (w, h, len(data)) + data + b"\nendstream")  # fmt: skip
        names.append((f"Q{n}", len(objs)))
        draw.append(b"q 150 0 0 150 %d 60 cm /Q%d Do Q" % (40 + n * 200, n))
    content = b"\n".join(draw)
    objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    xo = b" ".join(b"/%s %d 0 R" % (k.encode(), v) for k, v in names)
    objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> "
                b"/XObject << %s >> >> >>" % (len(objs), xo))  # fmt: skip
    objs[1] = b"<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % len(objs)
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


def test_a_code_reads_as_the_licence_lists_it() -> None:
    assert B.parse_code("not a bill") is None
    b = B.from_codes([ELEC, GAS])
    assert (b.region, b.supplier, b.codes, b.period) == ("E", "Brand", 2, "19112026-19112027")
    assert b.fuels["electricity"]["kwh"] == 2701 and b.fuels["gas"]["kwh"] == 14814
    assert b.fuels["electricity"]["meter_number"] == "1412345678901"
    assert B.from_codes([ELEC.replace("1412345678901", "2312345678901")]).region == "M"  # Yorkshire's distributor


def test_the_tariff_boxes_are_read() -> None:
    boxes = B.from_text(WORDS)
    assert boxes["_vat"] == {"included": False}
    e = boxes["electricity"]
    assert (e["tariff"], e["product_type"], e["unit_p"], e["standing_p"], e["kwh"]) == (
        "Standard Variable",
        "variable",
        27.044,
        65.994,
        2701,
    )
    assert boxes["gas"]["unit_p"] == 7.929 and B.payment_of(e["payment_said"]) == "standard_credit"
    e7 = B.from_text("Electricity tariff name Fix 12\nProduct type Fixed\nPayment method Direct Debit\nDay unit rate 30.1p/kWh\n"
                     "Night unit rate 12.5p/kWh\nStanding charge 50.2p/day\nEarly exit fee £75.00 per fuel")["electricity"]  # fmt: skip
    assert (e7["day_p"], e7["night_p"], e7["exit_fee_gbp"]) == (30.1, 12.5, 75.0)


def test_a_bills_pdf_gives_the_comparison_and_the_current_tariffs() -> None:
    b = B.bill(pdf_of(WORDS.splitlines(), [ELEC, GAS]))
    assert b.codes == 2 and b.region == "E" and b.warnings == []
    e, g = b.fuels["electricity"], b.fuels["gas"]
    assert (e["payment"], e["unit_p"], e["kwh"], e["includes_vat"]) == ("standard_credit", 27.044, 2701, False)
    assert g["standing_p"] == 35.712
    ts = {t["fuel"]: t for t in B.tariffs(b)}
    assert ts["electricity"]["rates"] == [{"label": "", "pence_per_kwh": 27.044, "bands": []}]
    assert ts["gas"]["payment"] == "standard_credit" and ts["gas"]["region"] == "E" and ts["gas"]["kind"] == "variable"
    from app.model import TariffIn

    for t in ts.values():
        TariffIn(**t)  # saves as it is


def test_codes_pasted_without_a_pdf_give_use_but_ask_for_prices() -> None:
    b = B.bill(None, ELEC + "\n" + GAS)
    assert b.fuels["gas"]["kwh"] == 14814 and B.tariffs(b) == []
    assert any("prices were not found" in w for w in b.warnings)


def test_not_a_pdf_is_refused() -> None:
    with pytest.raises(B.BillError):
        B.bill(b"\x89PNG\r\n")


def test_the_api_reads_a_bill(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post(
        "/api/v1/bill", files={"file": ("bill.pdf", pdf_of(WORDS.splitlines(), [ELEC, GAS]), "application/pdf")}
    )
    assert r.status_code == 200, r.text
    assert r.json()["bill"]["region"] == "E" and len(r.json()["tariffs"]) == 2
    assert client.post("/api/v1/bill", data={"text": "hello"}).status_code == 422
    # compared against, not saved: the bill may be another house's
    before = len(client.get("/api/v1/tariffs").json()["tariffs"])
    ts = {t["fuel"]: t for t in r.json()["tariffs"]}
    c = client.post("/api/v1/compare", json={"region": "E", "payment": "standard_credit", "smart_meter": False,
                                              "annual": {"electricity": {"kwh": 2701}, "gas": {"kwh": 14814}}, "current_tariffs": ts})  # fmt: skip
    assert c.status_code == 200, c.text
    expect = 2701 * 27.044 / 100 + 365 * 65.994 / 100 + 14814 * 7.929 / 100 + 365 * 35.712 / 100
    assert abs(c.json()["current_pounds"] - expect * 1.05) < 15  # before VAT on the bill: VAT added
    assert len(client.get("/api/v1/tariffs").json()["tariffs"]) == before
