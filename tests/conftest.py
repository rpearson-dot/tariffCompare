import pytest
from fastapi.testclient import TestClient

from app import config, store, usage


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TC_API_TOKEN", "test-token")
    monkeypatch.setenv("TC_ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("TC_UPDATE_CHECK", "false")
    config.get_settings.cache_clear()
    usage.clear()
    store.migrate()
    yield
    config.get_settings.cache_clear()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        c.headers["Authorization"] = "Bearer test-token"
        yield c


def tariff(**kw):
    base = {
        "supplier": "Acme",
        "name": "Fixed 12m",
        "fuel": "electricity",
        "kind": "fixed",
        "meter": "single",
        "payment": "direct_debit",
        "region": "C",
        "rates": [{"pence_per_kwh": 25.0}],
        "standing_charge_p_day": 50.0,
        "includes_vat": True,
    }
    base.update(kw)
    return base
