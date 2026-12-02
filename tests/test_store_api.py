from datetime import UTC, datetime

import pytest

from app import config, sanity, store
from app.model import TariffIn
from tests.conftest import tariff


def test_migration_backs_up_then_upgrades_and_refuses_newer_layout(monkeypatch):
    path = config.get_settings().db_path
    store.save(TariffIn.model_validate(tariff()))

    def v2(c):
        c.execute("ALTER TABLE tariff ADD COLUMN extra TEXT")

    monkeypatch.setattr(store, "STEPS", [*store.STEPS, v2])
    assert store.migrate() == 2
    assert list((path.parent / "backups").glob("tariffs-v1-*.db"))
    assert len(store.list_tariffs()) == 1  # the data came through
    monkeypatch.setattr(store, "STEPS", store.STEPS[:1])
    with pytest.raises(store.StoreError):
        store.migrate()  # a file from a newer version is not touched


def test_saving_the_same_offer_replaces_it():
    a, new_a = store.save(TariffIn.model_validate(tariff()))
    b, new_b = store.save(TariffIn.model_validate(tariff(rates=[{"pence_per_kwh": 26}])))
    assert new_a and not new_b and a.id == b.id
    assert len(store.list_tariffs()) == 1 and store.get(a.id).rates[0].pence_per_kwh == 26


def test_sanity_flags_pounds_typed_as_pence():
    ws = sanity.check(TariffIn.model_validate(tariff(rates=[{"pence_per_kwh": 0.25}])), 0.05)
    assert ws


def test_api_needs_token(client):
    client.headers.pop("Authorization")
    assert client.get("/api/v1/tariffs").status_code == 401
    assert client.get("/health").status_code == 200


def test_api_503_when_token_unset(client, monkeypatch):
    monkeypatch.setenv("TC_API_TOKEN", "")
    config.get_settings.cache_clear()
    assert client.get("/api/v1/info").status_code == 503


def test_api_crud_export_import_and_compare(client):
    r = client.post("/api/v1/tariffs", json=tariff())
    assert r.status_code == 200 and r.json()["new"]
    tid = r.json()["tariff"]["id"]
    client.post("/api/v1/tariffs", json=tariff(name="Variable", kind="variable", rates=[{"pence_per_kwh": 22}]))
    assert len(client.get("/api/v1/tariffs").json()["tariffs"]) == 2
    assert client.post("/api/v1/tariffs", json={**tariff(), "bogus": 1}).status_code == 422
    exp = client.get("/api/v1/export").json()
    assert exp["schema_version"] == 1 and len(exp["tariffs"]) == 2
    assert client.delete(f"/api/v1/tariffs/{tid}").status_code == 200
    assert client.delete(f"/api/v1/tariffs/{tid}").status_code == 404
    imp = client.post("/api/v1/import", json=exp).json()
    assert imp["imported"] == 2 and not imp["refused"]
    assert client.post("/api/v1/import", json={"schema_version": 9, "tariffs": []}).status_code == 422
    body = {"region": "C", "payment": "direct_debit", "annual": {"electricity": {"kwh": 2000}}, "current": {}}
    res = client.post("/api/v1/compare", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["by_fuel"]["electricity"]["quotes"]


def test_page_and_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert "<script>" not in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404


def test_reader_off_without_key(client):
    assert client.get("/api/v1/info").json()["reader"] is False
    r = client.post("/api/v1/extract", data={"text": "hello"})
    assert r.status_code == 422 and "TC_ANTHROPIC_API_KEY" in r.text


def test_every_saved_tariff_carries_the_date_it_was_gathered():
    saved, _ = store.save(TariffIn.model_validate(tariff()))
    assert saved.source.read_at is not None
    kept = datetime(2026, 3, 1, tzinfo=UTC)
    src = {"kind": "screenshot", "read_at": kept.isoformat()}
    again, _ = store.save(TariffIn.model_validate(tariff(name="Other", source=src)))
    assert again.source.read_at == kept  # a date the source gave is not overwritten
    changed = store.replace(saved.id, TariffIn.model_validate(tariff(rates=[{"pence_per_kwh": 27}])))
    assert changed.source.read_at is not None


def test_account_key_and_readings_never_reach_disk_or_logs(client, monkeypatch, caplog):
    from app import octopus
    from tests.test_integrations import octopus_app

    real = octopus.account_meters, octopus.consumption
    monkeypatch.setattr(octopus, "account_meters", lambda a, k, **kw: real[0](a, k, transport=octopus_app()))
    monkeypatch.setattr(octopus, "consumption", lambda m, k, **kw: real[1](m, k, transport=octopus_app()))
    key = "sk_live_SECRETKEY123"
    r = client.post("/api/v1/octopus/account", json={"account": "A-1234ABCD", "api_key": key})
    assert r.status_code == 200, r.text
    assert key not in r.text and "A-1234ABCD" not in r.text
    assert key not in caplog.text and "A-1234ABCD" not in caplog.text
    for p in config.get_settings().data_dir.rglob("*"):
        if p.is_file():
            blob = p.read_bytes()
            assert key.encode() not in blob and b"A-1234ABCD" not in blob


def test_page_has_one_region_shared_by_every_selector(client):
    js = client.get("/static/app.js").text
    assert "function setRegion" in js and js.count("tc_region") == 2
    assert "setRegion(r.region)" in js  # reading an account sets it too


def test_stamp_is_served_and_shown_on_results(client):
    r = client.get("/static/stamp.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and "<script" not in r.text
    assert "/static/stamp.svg" in client.get("/static/app.js").text
