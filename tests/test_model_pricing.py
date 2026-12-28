from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app import store
from app.model import TariffIn
from app.pricing import Home, Unpriceable, compare, price, usage_from_annual, usage_from_readings
from tests.conftest import tariff

VAT = 0.05


def saved(**kw):
    return store.save(TariffIn.model_validate(tariff(**kw)))[0]


def test_one_plain_rate_and_bands_rules():
    with pytest.raises(ValidationError):
        TariffIn.model_validate(tariff(meter="economy7"))  # needs two rates
    with pytest.raises(ValidationError):
        TariffIn.model_validate(tariff(region="Z"))
    with pytest.raises(ValidationError):
        TariffIn.model_validate(
            tariff(fuel="gas", meter="economy7", rates=[{"pence_per_kwh": 1}, {"pence_per_kwh": 2}])
        )
    with pytest.raises(ValidationError):
        TariffIn.model_validate(tariff(rates=[{"pence_per_kwh": 1, "bands": [{"start": "25:00", "end": "01:00"}]}]))


def test_annual_price_includes_standing_charge():
    t = saved()
    q = price(t, usage_from_annual("electricity", 2000), vat_rate=VAT)
    assert q.energy_pounds == pytest.approx(500.0)
    assert q.standing_pounds == pytest.approx(0.5 * 365)
    assert q.annual_pounds == pytest.approx(500.0 + 182.5)


def test_prices_without_vat_are_put_on_the_same_footing():
    inc = saved(name="inc")
    exc = saved(
        name="exc", includes_vat=False, rates=[{"pence_per_kwh": 25.0 / 1.05}], standing_charge_p_day=50.0 / 1.05
    )
    u = usage_from_annual("electricity", 2000)
    assert price(inc, u, vat_rate=VAT).annual_pounds == pytest.approx(price(exc, u, vat_rate=VAT).annual_pounds)


def test_economy7_uses_night_share_and_readings():
    t = saved(
        name="E7",
        meter="economy7",
        rates=[
            {"label": "day", "pence_per_kwh": 30},
            {"label": "night", "pence_per_kwh": 10, "bands": [{"start": "00:30", "end": "07:30"}]},
        ],
    )
    q = price(t, usage_from_annual("electricity", 1000, off_peak_share=0.5), vat_rate=VAT)
    assert q.energy_pounds == pytest.approx(200.0)
    start = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)  # winter: UTC is London
    rows = [(start + timedelta(minutes=30 * i), 1.0) for i in range(48 * 30)]
    q2 = price(t, usage_from_readings("electricity", rows), vat_rate=VAT)
    night_share = 14 / 48
    kwh = 48 * 30
    expect = kwh * (night_share * 0.10 + (1 - night_share) * 0.30)
    assert q2.energy_pounds / (365 / 30) == pytest.approx(expect, rel=0.02)


def test_short_run_of_readings_is_flagged_not_hidden():
    t = saved()
    rows = [(datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=30 * i), 0.2) for i in range(48 * 3)]
    q = price(t, usage_from_readings("electricity", rows), vat_rate=VAT)
    assert any("rough guess" in n for n in q.assumptions)
    with pytest.raises(Unpriceable):
        price(t, usage_from_readings("gas", rows), vat_rate=VAT)


def test_compare_ranks_many_options_per_supplier_and_skips_ineligible():
    saved(name="Cheap", rates=[{"pence_per_kwh": 20}])
    saved(name="Dear", rates=[{"pence_per_kwh": 30}])
    saved(name="Other region", region="A", rates=[{"pence_per_kwh": 1}])
    saved(name="Expired", valid_to=date(2020, 1, 1), rates=[{"pence_per_kwh": 1}])
    saved(name="Zero Bills Import", rates=[{"pence_per_kwh": 0}], standing_charge_p_day=0)
    saved(name="Agile Outgoing", rates=[{"pence_per_kwh": 15}])
    saved(name="Smart Export Guarantee", rates=[{"pence_per_kwh": 4}])
    saved(name="Gas fixed", fuel="gas", rates=[{"pence_per_kwh": 6}], standing_charge_p_day=30)
    saved(name="Gas dual", fuel="gas", requires_dual_fuel=True, supplier="Zed", rates=[{"pence_per_kwh": 4}])
    ts = store.list_tariffs()
    c = compare(
        ts,
        {"electricity": usage_from_annual("electricity", 2000), "gas": usage_from_annual("gas", 10000)},
        Home(region="C"),
        vat_rate=VAT,
    )
    names = [q.tariff.name for q in c.by_fuel["electricity"].quotes]
    assert names == ["Cheap", "Dear"]
    reasons = {t.name: why for t, why in c.by_fuel["electricity"].skipped}
    assert reasons["Other region"] == "a different region" and reasons["Expired"] == "no longer on sale"
    assert reasons["Zero Bills Import"].startswith("free") and reasons["Agile Outgoing"].startswith("an export tariff")
    assert reasons["Smart Export Guarantee"].startswith("an export tariff")
    # the cheapest gas needs electricity from the same supplier, so it is not paired with Acme electricity
    assert all(b.gas.tariff.name != "Gas dual" for b in c.bundles if b.electricity)
    assert c.bundles[0].annual_pounds <= c.bundles[-1].annual_pounds


def test_saving_against_current():
    cur = saved(name="Now", rates=[{"pence_per_kwh": 30}])
    saved(name="Better", rates=[{"pence_per_kwh": 20}])
    c = compare(
        store.list_tariffs(),
        {"electricity": usage_from_annual("electricity", 2000)},
        Home(region="C"),
        vat_rate=VAT,
        current={"electricity": cur},
    )
    assert c.current_pounds == pytest.approx(0.30 * 2000 + 182.5)
    assert c.by_fuel["electricity"].quotes[0].tariff.name == "Better"
