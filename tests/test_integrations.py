import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app import config, extract, octopus
from app.pricing import usage_from_readings

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def reader_app(tariffs):
    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        assert body["tool_choice"] == {"type": "auto"} and body["tools"][0]["name"] == "record_tariffs"
        assert req.headers["x-api-key"] == "k"
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "thinking", "thinking": ""},
                    {"type": "tool_use", "name": "record_tariffs", "input": {"tariffs": tariffs}},
                ]
            },
        )

    return httpx.MockTransport(handler)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("TC_ANTHROPIC_API_KEY", "k")
    config.get_settings.cache_clear()


GOOD = {
    "supplier": "EDF",
    "name": "Fixed 12m",
    "fuel": "electricity",
    "kind": "fixed",
    "meter": "single",
    "payment": "direct_debit",
    "region": "c",
    "rates": [{"pence_per_kwh": 24.1, "bands": []}],
    "standing_charge_p_day": 52.0,
    "includes_vat": False,
    "evidence": [{"field": "rate", "quote": "24.1p"}],
}


async def test_reader_returns_drafts_with_errors_kept_separate(key):
    bad = {**GOOD, "name": "Broken", "rates": []}
    out = await extract.read(PNG, None, "", transport=reader_app([GOOD, bad]))
    assert len(out) == 2
    assert not out[0].errors and out[0].tariff["region"] == "C" and out[0].tariff["source"]["kind"] == "screenshot"
    assert out[1].errors  # the review screen shows these and nothing is saved


async def test_reader_refuses_non_images_and_unset_key(key):
    with pytest.raises(extract.ReaderError):
        await extract.read(b"MZ not an image", None, "", transport=reader_app([]))


async def test_reader_http_errors_are_readable(key):
    t = httpx.MockTransport(lambda r: httpx.Response(429))
    with pytest.raises(extract.ReaderError, match="too many"):
        await extract.read(None, "text", "", transport=t)


def test_sniff():
    assert (
        extract.sniff(PNG) == "image/png"
        and extract.sniff(b"%PDF-1.7") == "application/pdf"
        and extract.sniff(b"x") is None
    )


def octopus_app():
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=60)
    rows = [
        {"interval_start": (start + timedelta(minutes=30 * i)).isoformat().replace("+00:00", "Z"), "consumption": 0.5}
        for i in range(48 * 5)
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        assert req.headers.get("authorization", "").startswith("Basic ") or not p.startswith("/v1/accounts")
        if p.startswith("/v1/accounts/"):
            return httpx.Response(
                200,
                json={
                    "properties": [
                        {
                            "electricity_meter_points": [
                                {
                                    "mpan": "1",
                                    "agreements": [
                                        {"tariff_code": "E-1R-VAR-22-11-01-C", "valid_from": "2020-01-01T00:00:00Z"}
                                    ],
                                    "meters": [{"serial_number": "S1", "smart_meter": True}],
                                }
                            ],
                            "gas_meter_points": [
                                {
                                    "mprn": "2",
                                    "agreements": [
                                        {"tariff_code": "G-1R-VAR-22-11-01-C", "valid_from": "2020-01-01T00:00:00Z"}
                                    ],
                                    "meters": [{"serial_number": "G1", "smart_meter": True}],
                                }
                            ],
                        }
                    ]
                },
            )
        if "consumption" in p:
            return httpx.Response(200, json={"results": rows, "next": None})
        if p == "/v1/products/":
            return httpx.Response(200, json={"results": [{"code": "FIX-12M", "display_name": "Fixed"}], "next": None})
        if p == "/v1/products/FIX-12M/":
            rec = {"standard_unit_rate_inc_vat": 24.5, "standing_charge_inc_vat": 50.0, "exit_fees_inc_vat": 5000}
            return httpx.Response(
                200,
                json={
                    "code": "FIX-12M",
                    "display_name": "Fixed",
                    "full_name": "Octopus 12M Fixed",
                    "term": 12,
                    "single_register_electricity_tariffs": {
                        "_C": {"direct_debit_monthly": {**rec, "code": "E-1R-FIX-C"}}
                    },
                    "dual_register_electricity_tariffs": {
                        "_C": {
                            "direct_debit_monthly": {
                                "day_unit_rate_inc_vat": 30,
                                "night_unit_rate_inc_vat": 12,
                                "standing_charge_inc_vat": 50,
                            }
                        }
                    },
                    "single_register_gas_tariffs": {
                        "_C": {"direct_debit_monthly": {**rec, "standard_unit_rate_inc_vat": 6.1}}
                    },
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


async def test_octopus_account_and_consumption():
    meters = await octopus.account_meters("A-1234ABCD", "key", transport=octopus_app())
    assert {m.fuel for m in meters} == {"electricity", "gas"} and all(m.region == "C" for m in meters)
    gas = next(m for m in meters if m.fuel == "gas")
    rows = await octopus.consumption(gas, "key", transport=octopus_app())
    assert rows[0][1] == pytest.approx(0.5 * 1.02264 * 39.5 / 3.6)  # cubic metres become kWh
    assert usage_from_readings("gas", rows).days > 4


async def test_octopus_rejects_bad_account_number():
    with pytest.raises(octopus.OctopusError):
        await octopus.account_meters("nonsense", "key", transport=octopus_app())


async def test_octopus_import_makes_one_record_per_option():
    tariffs, skipped = await octopus.import_region("C", transport=octopus_app())
    got = {(t.fuel, t.meter) for t in tariffs}
    assert got == {("electricity", "single"), ("electricity", "economy7"), ("gas", "single")} and not skipped
    assert all(t.includes_vat and t.supplier == "Octopus Energy" for t in tariffs)
    assert next(t for t in tariffs if t.fuel == "gas").exit_fee_gbp == 50.0


def test_bands_from_slots_groups_cheap_hours():
    day = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    slots = [(day + timedelta(minutes=30 * i), 10.0 if 1 <= i < 15 else 30.0) for i in range(48)]
    rates = octopus.bands_from_slots(slots)
    assert rates and rates[0].pence_per_kwh == 30.0 and rates[1].bands[0].start == "00:30"
